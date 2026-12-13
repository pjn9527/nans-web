from flask import Blueprint

# 1. 创建蓝图对象
bp = Blueprint('main', __name__, cli_group=None)

# 2. 导入路由 (必须放在最后，防止循环引用)
from app.main import routes, showcase, project_admin, poetry_publish
