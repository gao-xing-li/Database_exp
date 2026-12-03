"""为同一浏览器的不同工作页分开保存登录状态。业务数据和账号校验共用。"""
from flask import request
from flask.sessions import SecureCookieSessionInterface
from werkzeug.middleware.dispatcher import DispatcherMiddleware


WINDOWS = {"manager": "店长", "customer1": "会员一", "customer2": "会员二",
           "inventory": "仓管", "clerk": "店员"}


class WindowSessions(SecureCookieSessionInterface):
    def get_cookie_name(self, app):
        name = super().get_cookie_name(app)
        window = request.environ.get("store.window")
        return f"{name}_{window}" if window else name

    def get_cookie_path(self, app):
        if request.environ.get("store.window"):
            return request.script_root + "/"
        return super().get_cookie_path(app)


def install_windows(app):
    application = app.wsgi_app

    def mount(window):
        def serve(environ, start_response):
            environ["store.window"] = window
            return application(environ, start_response)
        return serve

    app.session_interface = WindowSessions()
    app.wsgi_app = DispatcherMiddleware(application, {
        f"/windows/{key}": mount(key) for key in WINDOWS
    })

    @app.context_processor
    def window_links():
        window = request.environ.get("store.window", "")
        base = request.script_root.removesuffix(f"/windows/{window}") if window else request.script_root
        return {"window_key": window, "window_label": WINDOWS.get(window),
                "work_windows": [(label, f"{base}/windows/{key}/") for key,label in WINDOWS.items()]}
