"""Run a read-only Neo4j connectivity check from a Modal container."""
import os
import socket
import ssl
from urllib.parse import urlsplit

import modal

app = modal.App("medrag-neo4j-probe")
# Match the Neo4j driver in backend/requirements-runtime.txt.
image = modal.Image.debian_slim(python_version="3.11").pip_install("neo4j==5.20.0", "certifi")
secret = modal.Secret.from_name("medrag-demo")


@app.function(image=image, secrets=[secret], timeout=90)
def probe():
    import certifi
    from neo4j import GraphDatabase

    keys = ("NEO4J_URI", "NEO4J_USER", "NEO4J_PASSWORD")
    missing = [key for key in keys if not os.environ.get(key)]
    if missing:
        print("Missing secret keys:", ", ".join(missing))
        return

    uri = urlsplit(os.environ["NEO4J_URI"])
    if uri.scheme != "neo4j+s" or not uri.hostname or uri.username is not None:
        print("NEO4J_URI must be the Aura neo4j+s:// connection URI without credentials.")
        return

    host, port = uri.hostname, uri.port or 7687
    stage = "DNS"
    try:
        socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        print("DNS: OK")
        stage = "TCP"
        with socket.create_connection((host, port), timeout=8):
            print("TCP: OK")
    except OSError as error:
        print(f"{stage}: FAILED ({type(error).__name__})")
        return

    for label, ca_file in (("system CA bundle", None), ("certifi CA bundle", certifi.where())):
        try:
            context = ssl.create_default_context(cafile=ca_file)
            with socket.create_connection((host, port), timeout=8) as connection:
                with context.wrap_socket(connection, server_hostname=host):
                    print(f"TLS ({label}): OK")
            if ca_file:
                os.environ["SSL_CERT_FILE"] = ca_file
            break
        except ssl.SSLCertVerificationError as error:
            print(f"TLS ({label}): FAILED ({error.verify_code}: {error.verify_message})")
        except OSError as error:
            print(f"TLS ({label}): FAILED ({type(error).__name__})")
    else:
        return

    auth = (os.environ["NEO4J_USER"], os.environ["NEO4J_PASSWORD"])
    for label, endpoint in (
        ("Direct Bolt", uri._replace(scheme="bolt+s", query="").geturl()),
        ("Aura routing", uri.geturl()),
    ):
        try:
            with GraphDatabase.driver(endpoint, auth=auth, connection_timeout=8,
                                      connection_acquisition_timeout=12) as driver:
                driver.verify_connectivity()
                with driver.session(default_access_mode="READ") as session:
                    session.run("RETURN 1 AS ok").consume()
            print(f"{label}: OK")
        except Exception as error:
            code = getattr(error, "code", "")
            code = f", {code}" if isinstance(code, str) and code.startswith("Neo.") else ""
            print(f"{label}: FAILED ({type(error).__name__}{code})")
