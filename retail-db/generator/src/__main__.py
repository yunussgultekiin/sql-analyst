import logging
from .pipeline import SeedBuildPipeline
from .settings import Settings

LOG_FORMAT = "%(asctime)s %(levelname)s %(message)s"

def main() -> None:
    logging.basicConfig(level=logging.INFO, format=LOG_FORMAT)
    SeedBuildPipeline(Settings.from_environment()).run()

if __name__ == "__main__":
    main()
