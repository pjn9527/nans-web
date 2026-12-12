from flask import jsonify, render_template, request
from app import db
from app.errors import bp  # <--- 刚才报错就是因为缺了这一行！

@bp.app_errorhandler(404)
def not_found_error(error):
    if (request.method in ("GET", "HEAD") and
            not request.path.startswith(("/api/", "/admin/", "/static/", "/project-media/", "/project-pages/")) and
            request.accept_mimetypes.best_match(["application/json", "text/html"]) == "text/html"):
        return render_template("site/notice.html", missing=True), 404
    if request.endpoint in ("main.project_detail", "main.project_by_id"):
        return jsonify(error="Project not found"), 404
    return jsonify({
        'error': 'Not Found', 
        'message': 'The requested URL was not found on the server.'
    }), 404

@bp.app_errorhandler(500)
def internal_error(error):
    db.session.rollback()
    return jsonify({
        'error': 'Internal Server Error',
        'message': 'An unexpected error has occurred.'
    }), 500
