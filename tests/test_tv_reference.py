import socket
import struct
import time
import unittest

import numpy as np

from antik_remote.voice.tv_reference import ReferenceBuffer, ReferenceReceiver, decode_packet


def packet(rate, samples):
    return struct.pack("<I", rate) + np.asarray(samples, dtype="<i2").tobytes()


def free_udp_port():
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class BufferTests(unittest.TestCase):
    def test_push_and_read_keep_order(self):
        buf = ReferenceBuffer()
        buf.push(np.array([1, 2, 3], dtype=np.int16))
        buf.push(np.array([4, 5], dtype=np.int16))
        np.testing.assert_array_equal(buf.read(4), [1, 2, 3, 4])
        np.testing.assert_array_equal(buf.read(1), [5])

    def test_underrun_is_zero_padded(self):
        buf = ReferenceBuffer()
        buf.push(np.array([7, 8], dtype=np.int16))
        np.testing.assert_array_equal(buf.read(4), [7, 8, 0, 0])
        self.assertEqual(buf.buffered(), 0)

    def test_overflow_drops_oldest(self):
        buf = ReferenceBuffer(max_seconds=1.0)  # 16000 samples
        buf.push(np.arange(16000, dtype=np.int16))
        buf.push(np.full(10, 9, dtype=np.int16))
        self.assertEqual(buf.buffered(), 16000)
        self.assertEqual(buf.read(16000)[-1], 9)
        self.assertEqual(buf.read(1)[0], 0)  # only zero padding left

    def test_shift_positive_delays_and_negative_advances(self):
        buf = ReferenceBuffer()
        buf.push(np.array([1, 2, 3], dtype=np.int16))
        buf.shift(2)
        np.testing.assert_array_equal(buf.read(5), [0, 0, 1, 2, 3])
        buf.push(np.array([1, 2, 3], dtype=np.int16))
        buf.shift(-1)
        np.testing.assert_array_equal(buf.read(2), [2, 3])

    def test_active_after_push_only(self):
        buf = ReferenceBuffer()
        self.assertFalse(buf.active())
        buf.push(np.zeros(1, dtype=np.int16))
        self.assertTrue(buf.active())
        self.assertFalse(buf.active(within=-1))


class DecodeTests(unittest.TestCase):
    def test_16k_packet_is_unchanged(self):
        samples = np.arange(-5, 5, dtype=np.int16)
        np.testing.assert_array_equal(decode_packet(packet(16000, samples)), samples)

    def test_48k_packet_is_resampled_to_16k(self):
        decoded = decode_packet(packet(48000, np.zeros(4800, dtype=np.int16)))
        self.assertEqual(decoded.size, 1600)
        self.assertEqual(decoded.dtype, np.int16)

    def test_short_or_empty_packet_gives_nothing(self):
        self.assertEqual(decode_packet(b"ab").size, 0)
        self.assertEqual(decode_packet(packet(16000, [])).size, 0)


class ReceiverTests(unittest.TestCase):
    def test_round_trip_over_udp(self):
        buf = ReferenceBuffer()
        port = free_udp_port()
        receiver = ReferenceReceiver(buf, port=port).start()
        self.addCleanup(receiver.stop)
        sender = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.addCleanup(sender.close)
        sender.sendto(packet(16000, [10, 20, 30]), ("127.0.0.1", port))
        deadline = time.monotonic() + 2
        while buf.buffered() < 3 and time.monotonic() < deadline:
            time.sleep(0.01)
        np.testing.assert_array_equal(buf.read(3), [10, 20, 30])
        self.assertEqual(receiver.packets, 1)

    def test_busy_port_does_not_crash(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as taken:
            taken.bind(("127.0.0.1", 0))
            receiver = ReferenceReceiver(ReferenceBuffer(), port=taken.getsockname()[1]).start()
            receiver.stop()


if __name__ == "__main__":
    unittest.main()


class ResamplerTests(unittest.TestCase):
    def test_no_drift_across_uneven_packets(self):
        from antik_remote.voice.tv_reference import Resampler

        for rate in (44100, 48000):
            resampler = Resampler(rate)
            total = sum(resampler.process(np.zeros(4096, dtype=np.int16)).size for _ in range(rate * 60 // 4096))
            expected = (rate * 60 // 4096) * 4096 * 16000 / rate
            self.assertLessEqual(abs(total - expected), 1, rate)

    def test_keeps_speech_band_and_removes_high_tone(self):
        from antik_remote.voice.tv_reference import Resampler

        t = np.arange(48000) / 48000
        low = (8000 * np.sin(2 * np.pi * 1000 * t)).astype(np.int16)
        high = (8000 * np.sin(2 * np.pi * 15000 * t)).astype(np.int16)
        for signal, keep in ((low, True), (high, False)):
            resampler = Resampler(48000)
            out = np.concatenate([resampler.process(signal[i:i + 4096]) for i in range(0, signal.size, 4096)])
            rms = np.sqrt(np.mean(out[1000:].astype(np.float64) ** 2))
            if keep:
                self.assertGreater(rms, 8000 / np.sqrt(2) * 0.9)
            else:
                self.assertLess(rms, 8000 / np.sqrt(2) * 0.05)
