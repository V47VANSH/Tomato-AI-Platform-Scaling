"""Start the embedder:  python -m embedder"""

import os

from tomato_common.logs import configure_logs
from tomato_common.redaction import Redactor, find_secrets
from tomato_common.web import create_server

from embedder.app import create_embedder
from embedder.judge import Judge
from embedder.model import Model
from embedder.settings import Settings


def main() -> None:
    settings = Settings()
    configure_logs("embedder", settings.log_level, Redactor(find_secrets(os.environ)))
    model = Model(settings.model_folder, settings.threads)
    judge = Judge(settings.judge_folder, settings.threads)
    app = create_embedder(model, judge, settings.at_once)
    create_server(app, settings.host, settings.port).run()


if __name__ == "__main__":
    main()
