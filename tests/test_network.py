import pytest

from ai_live_interpreter.network import listen, private_address, usable


@pytest.mark.parametrize("address, good", [
    ("192.168.1.20", True), ("10.0.0.4", True), ("172.20.10.2", True),
    ("127.0.0.1", False), ("169.254.3.4", False), ("0.0.0.0", False), ("8.8.8.8", False), ("100.64.0.7", False),
])
def test_only_private_addresses(address, good):
    assert usable(address) is good


def test_private_address_of_this_computer():
    address = private_address()
    assert address == "" or usable(address)


def test_listens_only_where_it_should():
    (one,) = listen(0, "")
    port = one.getsockname()[1]
    assert one.getsockname()[0] == "127.0.0.1"
    with pytest.raises(OSError):
        listen(port, "")
    one.close()
