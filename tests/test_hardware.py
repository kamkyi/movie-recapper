from recapper.services.hardware import driver_warning, parse_nvidia_smi


def test_parse_nvidia_smi():
    gpus = parse_nvidia_smi("NVIDIA GeForce GTX 950, 2048, 580.95.05\n")
    assert gpus == [{"vendor": "nvidia", "name": "NVIDIA GeForce GTX 950", "vram_mb": 2048, "driver": "580.95.05"}]


def test_driver_warning_for_old_cards():
    assert driver_warning({"vendor": "nvidia", "name": "NVIDIA GeForce GTX 950", "driver": "580.95"}) is None
    assert "580" in driver_warning({"vendor": "nvidia", "name": "NVIDIA GeForce GTX 950", "driver": "590.10"})
    assert driver_warning({"vendor": "nvidia", "name": "NVIDIA GeForce RTX 4090", "driver": "595.1"}) is None
