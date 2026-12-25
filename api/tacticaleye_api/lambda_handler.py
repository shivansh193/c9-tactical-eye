"""Runs the API behind API Gateway on AWS Lambda."""

from mangum import Mangum

from .main import app

_api = Mangum(app, lifespan="off")


def handler(event, context):
    # The scheduled ping only has to load this module, so that a visitor does not
    # wait for a cold start.
    if event.get("source") == "aws.events":
        # Also load what requests would otherwise import on first use.
        import scipy.stats  # noqa: F401
        import sklearn.cluster  # noqa: F401
        import xgboost  # noqa: F401

        return {"warm": True}
    return _api(event, context)
