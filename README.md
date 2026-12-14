# nans-web

我写代码研究市场，也做些自己用的小工具。在个人网站 [PJN' portfolio](https://panjiannan.site/) 上，我记录这些项目的开发过程，也留了一页读诗词。

<p align="center">
  <img src="app/static/assets/verse-1.svg" width="32%" alt="晨雾中的青山">
  <img src="app/static/assets/verse-2.svg" width="32%" alt="月照江面">
  <img src="app/static/assets/verse-3.svg" width="32%" alt="秋日归雁">
</p>

## 网站功能

以下介绍对应仓库中的版本，线上更新可能稍晚。

- **项目选集**　只有一个项目时，首页用大幅封面展示它。项目多起来后，首页切换为列表。每个项目可以搭配截图、交互演示和开发日志。
- **[诗词阅读](https://panjiannan.site/poetry)**　中英文默认横排，中文也可切换为从左到右的竖排。可按语种和作者筛选，检索题目、原文和译文。收录译文时可切换对照。支持键盘翻篇、触屏滑动和自动播放。
- **诗词同步**　我在 Zotero 里整理诗词，给写好的笔记加上「已定稿」标签。云端程序每分钟检查一次更新。修订时去掉标签，读者仍能看到上一版。定稿后重新加上标签，原链接就会显示新内容。
- **项目编辑**　可以手写介绍，也可以从公开的 GitHub 仓库生成草稿。源仓库更新后，逐项选择要采纳的改动，预览后再发布。

网站支持中英文界面和深浅两种主题。后端使用 Flask 和 SQLAlchemy，[前端](app/templates/site/) 使用 Jinja 模板、CSS 和原生 JavaScript，无需单独构建。

## 本地运行

在仓库根目录激活 Python 3.12 虚拟环境。在本地 `.env` 文件中给 `SECRET_KEY` 设置一个随机值。留空 `DATABASE_URL` 即可使用默认的 SQLite 数据库 `app.db`。

```sh
python -m pip install -r requirements.txt
python -m flask --app microblog db upgrade
python -m flask --app microblog run --port 5050
```

打开[本地首页](http://127.0.0.1:5050/)。新数据库里没有项目，首页会先显示个人简介。[诗词阅读器](app/main/poetry.py)读取网站数据库的 `poem` 表。新记录默认隐藏，至少一首设为公开后才显示「诗词」入口。诗词正文和译文保留换行，修改题目不改变链接。数据库迁移只建表，仓库不含个人文库。

仓库包含[签名发布接口](app/main/poetry_publish.py)。线上使用的 Zotero 读取程序独立部署，运行本仓库不会连接个人文库。发布端通过服务器命令行配对，网站只保存验证公钥。导入时会按指定顺序公开作品，只有明确撤回的条目会隐藏。运行 `python -m flask --app microblog unpair-poetry` 可停止接收更新，已发布的诗词仍然可读。

<details>
<summary>把示例项目发布到本地首页</summary>

在仓库根目录另开一个终端，激活同一个虚拟环境，运行 `python -m flask --app microblog shell`。首次使用时，在 Flask Shell 中创建本地账号。

```python
from getpass import getpass

user = User(username="admin", email="admin@example.invalid")
user.set_password(getpass("设置本地密码 "))
db.session.add(user)
db.session.commit()
exit()
```

1. 用 `admin` 和刚设置的密码登录[本地后台](http://127.0.0.1:5050/admin/)。
2. 在 [Gemini Local Archiver](app/content/projects.json) 旁点击「载入草稿」，预览项目页。
3. 勾选「前台展示」，点击「发布项目」，刷新首页即可看到项目封面。

</details>
