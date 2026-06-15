"""
app.py — Flask application factory with Socket.IO support for real-time chat
"""
import os, socket
from flask import Flask, g, render_template, request
from flask_socketio import SocketIO
from config import Config
from db.database import init_db
from core.auth import load_current_user
from core.module_loader import discover_and_register, get_enabled_modules_for_user
from routes.auth_routes import auth_bp
from routes.dashboard_routes import dashboard_bp
from routes.admin_routes import admin_bp
from routes.network_routes import network_bp
from routes.installer_routes import installer_bp


def create_app(config=Config) -> Flask:
    app = Flask(__name__)
    app.secret_key = config.SECRET_KEY
    app.config["MAX_CONTENT_LENGTH"] = 20 * 1024 * 1024  # 20 MB upload limit
    app.config.from_object(config)

    with app.app_context():
        init_db()

    app.register_blueprint(auth_bp)
    app.register_blueprint(dashboard_bp)
    app.register_blueprint(admin_bp)
    app.register_blueprint(network_bp)
    app.register_blueprint(installer_bp)

    with app.app_context():
        discover_and_register(app)

    @app.before_request
    def before_request():
        if request.path.startswith("/static"):
            return

        client_ip = request.headers.get("X-Forwarded-For", request.remote_addr)
        if client_ip and "," in client_ip:
            client_ip = client_ip.split(",")[0].strip()

        if client_ip in ("127.0.0.1", "::1", "localhost"):
            load_current_user()
            return

        from core.network_manager import check_node_access
        access = check_node_access(client_ip)

        if access == "blocked":
            return render_template("errors/blocked.html", ip=client_ip), 403

        if access in ("pending", "new"):
            g.node_pending = True
            g.node_ip = client_ip
            load_current_user()
            return

        load_current_user()

    @app.context_processor
    def inject_globals():
        user = getattr(g, "user", None)
        sidebar_modules = []
        if user and user.get("role_id"):
            sidebar_modules = get_enabled_modules_for_user(user["role_id"])
        return {
            "current_user": user,
            "sidebar_modules": sidebar_modules,
            "permissions": getattr(g, "permissions", {}),
            "node_pending": getattr(g, "node_pending", False),
            "node_ip": getattr(g, "node_ip", None),
        }

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(e):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def server_error(e):
        return render_template("errors/500.html"), 500

    return app


# Create Socket.IO instance
socketio = SocketIO()


if __name__ == "__main__":
    def get_local_ip():
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            ip = s.getsockname()[0]
            s.close()
            return ip
        except Exception:
            return "127.0.0.1"

    application = create_app()
    
    # Initialize Socket.IO with the Flask app
    socketio.init_app(application, cors_allowed_origins="*", async_mode='eventlet')
    
    # Initialize Inter-Com module's Socket.IO handlers
    try:
        from modules.inter_com import init_socketio as init_intercom_socketio
        init_intercom_socketio(socketio)
        print("  ✓ Inter-Com Socket.IO handlers initialized")
    except Exception as e:
        print(f"  ⚠ Could not initialize Inter-Com Socket.IO: {e}")
    
    local_ip = get_local_ip()
    print("\n" + "="*52)
    print("  ModuCore is running!")
    print(f"  Local:    http://127.0.0.1:8000")
    print(f"  Network:  http://{local_ip}:8000")
    print("  Real-time Chat: Enabled (Socket.IO)")
    print("="*52 + "\n")
    socketio.run(application, debug=False, host="0.0.0.0", port=8000)
