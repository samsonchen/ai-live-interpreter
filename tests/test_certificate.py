import asyncio
import ssl

from ai_live_interpreter.certificate import server_context


def test_only_for_this_address():
    async def connect(trusted, name):
        server = await asyncio.start_server(lambda r, w: w.close(), "127.0.0.1", 0, ssl=mine)
        try:
            _, writer = await asyncio.open_connection("127.0.0.1", server.sockets[0].getsockname()[1], ssl=trusted, server_hostname=name)
            certificate = writer.get_extra_info("ssl_object").getpeercert(True)
            writer.close()
            return certificate
        except ssl.SSLCertVerificationError:
            return None
        finally:
            server.close()

    mine = server_context("192.168.7.5")
    anyone = ssl.create_default_context()
    assert asyncio.run(connect(anyone, "192.168.7.5")) is None  # nobody vouches for it
    anyone.check_hostname, anyone.verify_mode = False, ssl.CERT_NONE
    seen = asyncio.run(connect(anyone, "192.168.7.5"))
    trusting = ssl.create_default_context(cadata=ssl.DER_cert_to_PEM_cert(seen))
    assert asyncio.run(connect(trusting, "192.168.7.5")) == seen
    assert asyncio.run(connect(trusting, "192.168.7.6")) is None
