"""Start the pretend login service:  python -m mock_login"""

import uvicorn

from mock_login.app import create_mock_login
from mock_login.settings import Settings


def main() -> None:
    settings = Settings()
    uvicorn.run(create_mock_login(settings), host=settings.host, port=settings.port, access_log=False)


if __name__ == "__main__":
    main()
