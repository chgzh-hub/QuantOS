"""Start the read-only Windows QMT gateway."""

from .config import GatewayConfig
from .server import serve

if __name__ == "__main__":
    serve(GatewayConfig.from_environment())
