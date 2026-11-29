// Copies the TV sound of the web TV player to ANTIK's voice service, which uses it as a reference for echo cancellation.
// captureStream() only copies the audio, so the TV keeps playing even if this fails.
// Packet: uint32 little-endian sample rate, then mono int16 samples, sent base64 through window.antikRemoteTapSend.
(() => {
    if (window !== window.top || location.origin !== "https://webtv.sk" || window.antikRemoteTap) return;

    const video = () => Array.from(document.querySelectorAll("video"))
        .find(element => element.getClientRects().length > 0);
    const tap = { state: "waiting", rate: null, sent: 0 };
    window.antikRemoteTap = tap;
    let current = null; // { media, ctx, nodes: [] }

    function stop() {
        if (!current) return;
        for (const node of current.nodes) {
            try { node.disconnect(); } catch (error) { /* already gone */ }
        }
        try { current.ctx.close(); } catch (error) { /* already closed */ }
        current = null;
    }

    function start(media) {
        const stream = media.captureStream ? media.captureStream() : media.mozCaptureStream?.();
        if (!stream || stream.getAudioTracks().length === 0) return false;
        const ctx = new AudioContext();
        const source = ctx.createMediaStreamSource(stream);
        const proc = ctx.createScriptProcessor(4096, 2, 1);
        const silent = ctx.createGain();
        silent.gain.value = 0; // the processor only runs while connected to the destination; a zero gain keeps it silent
        source.connect(proc);
        proc.connect(silent);
        silent.connect(ctx.destination);
        proc.onaudioprocess = event => {
            const left = event.inputBuffer.getChannelData(0);
            const right = event.inputBuffer.numberOfChannels > 1 ? event.inputBuffer.getChannelData(1) : left;
            const gain = media.muted ? 0 : media.volume; // match what the speakers play
            const packet = new Uint8Array(4 + left.length * 2);
            const view = new DataView(packet.buffer);
            view.setUint32(0, ctx.sampleRate, true);
            for (let i = 0; i < left.length; i++) {
                const mono = ((left[i] + right[i]) / 2) * gain;
                const clamped = Math.max(-1, Math.min(1, mono));
                view.setInt16(4 + i * 2, Math.round(clamped * 32767), true);
            }
            if (window.antikRemoteTapSend) {
                let binary = "";
                for (let i = 0; i < packet.length; i++) binary += String.fromCharCode(packet[i]);
                window.antikRemoteTapSend(btoa(binary));
                tap.sent += 1;
            }
        };
        current = { media, ctx, nodes: [source, proc, silent] };
        tap.rate = ctx.sampleRate;
        return true;
    }

    function tick() {
        const media = video();
        if (current && current.media !== media) stop();
        if (!media) {
            tap.state = "no-video";
            return;
        }
        if (!current) {
            try {
                if (!start(media)) {
                    tap.state = "no-audio-track";
                    return;
                }
                tap.state = "capturing";
            } catch (error) {
                stop();
                tap.state = "capture-failed";
                return;
            }
        }
        if (current.ctx.state !== "running") current.ctx.resume().catch(() => {});
    }

    tick();
    setInterval(tick, 2000);
})();
