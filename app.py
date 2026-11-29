import logging

from dotenv import load_dotenv
from flask import Flask, jsonify
from werkzeug.exceptions import HTTPException
from werkzeug.middleware.proxy_fix import ProxyFix

load_dotenv()

from config import Config


def create_app(settings=None, rag_service=None):
    app = Flask(__name__)
    app.config.from_object(Config)
    app.config.update(settings or {})
    if app.config["TRUST_PROXY"]:
        app.wsgi_app = ProxyFix(app.wsgi_app, x_proto=1, x_host=1, x_for=1)
    if rag_service is not None:
        app.extensions["rag_service"] = rag_service
    from routes.main import main_bp
    app.register_blueprint(main_bp)

    @app.errorhandler(HTTPException)
    def http_error(error):
        return jsonify({"status": "invalid_request", "error": error.description}), error.code

    return app


logging.basicConfig(level=logging.INFO)
app = create_app()

if __name__ == "__main__":
    import os
    app.run(host="0.0.0.0", port=int(os.getenv("PORT", "5000")), debug=False)
