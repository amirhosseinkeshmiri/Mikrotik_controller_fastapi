from app.services.usage import bytes_to_gb, gb_to_bytes


def test_gb_and_bytes_helpers_use_binary_gigabytes() -> None:
    assert gb_to_bytes(1.5) == 1_610_612_736
    assert bytes_to_gb(1_610_612_736) == 1.5
