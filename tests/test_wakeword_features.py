from antik_remote.voice import wakeword


def test_copies_feature_models_from_training_folder(tmp_path):
    source = tmp_path / "source"
    target = tmp_path / "target"
    source.mkdir()
    for name in wakeword.FEATURE_MODELS:
        (source / name).write_bytes(b"model")
    added = wakeword.ensure_feature_models(target=target, source=source)
    assert sorted(added) == sorted(wakeword.FEATURE_MODELS)
    for name in wakeword.FEATURE_MODELS:
        assert (target / name).read_bytes() == b"model"


def test_existing_feature_models_are_left_alone(tmp_path):
    target = tmp_path / "target"
    target.mkdir()
    for name in wakeword.FEATURE_MODELS:
        (target / name).write_bytes(b"kept")
    assert wakeword.ensure_feature_models(target=target, source=tmp_path / "none") == []
    assert (target / wakeword.FEATURE_MODELS[0]).read_bytes() == b"kept"
