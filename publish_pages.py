# -*- coding: utf-8 -*-
"""把《2027高考志愿填报指南》网页版发布为 GitHub Pages 仓库。

仓库内容固定为三个文件（与本目录 git 跟踪一致，以工作区当前内容为准）：
- index.html    成品网页（图片已 base64 内联，无外部依赖）
- README.md     整本书介绍（静态，如需改请先编辑本文件再发布）
- LICENSE       开源许可（CC BY-NC 4.0：可分发、可修改、禁商用）

CHANGELOG.md 只保留在本地作版本记录，不再发布到仓库。

用法（PAT 只从环境变量读，不落盘、不进仓库、不进 remote URL）：
    set GAOKAO_PAGES_PAT=<PAT>          # cmd；PowerShell 用 $env:GAOKAO_PAGES_PAT="..."
    python publish_pages.py --dry-run   # 不联网，只核对文件清单、大小与脱敏
    python publish_pages.py             # 更新仓库 → 推文件 → 启用 Pages → 远端校验
    python publish_pages.py --fix-history  # 把 main 历史收拢为单一 noreply root 提交

默认用 GitHub Git Data API 直推（本机 git push 到 github.com 常被网络拦截），
作者邮箱用 noreply，避免个人邮箱进入公开仓库。

注意：
- 首次发布会把本目录的 README.md 同步为本地最新版（线上若为旧版会被覆盖）。
- 线上历史若含早期 git push 提交的个人邮箱，请先跑一次 --fix-history 收拢历史。
- 本脚本文件本身不进发布集合，不会出现在 Pages 站点。
"""
import os
import sys
import json
import time
import base64
import hashlib
import argparse
import urllib.request
import urllib.error

ROOT = os.path.dirname(os.path.abspath(__file__))
REPO = "gaokao-2027-guide"
API = "https://api.github.com"
FALLBACK_OWNER = "JackieZheng"
TITLE = "2027高考志愿填报指南"

# 发布文件集合（与线上仓库/本地 git 跟踪一致；CHANGELOG 仅本地保留，不发布）
PUBLISH_FILES = ["index.html", "README.md", "LICENSE"]

# 姊妹篇《指北》在线地址（仅用于终端提示，不写入发布文件）
SISTER_URL = "https://jackiezheng.github.io/gaokao-2027-notes/"

# 发布前脱敏：发布文件里不得出现本机路径、用户名或个人邮箱
BAD_PATTERNS = (
    r"[A-Za-z]:[\\/]", "JackieZheng", "AppData", "WorkBuddy",
    "\u9ad8\u62a5\u6307\u5bfc", "sohu.com", "users.noreply.github.com",
)

# 白名单：含 JackieZheng 但属公开仓库/站点合法引用（README 关联项目等），不视为敏感信息；
# 检查前先剔除这些片段（含裸仓库引用文本，如 Markdown 链接显示名），
# 其余位置（本机路径 / 邮箱 / 纯文本）出现 JackieZheng 仍会命中 BAD_PATTERNS。
ALLOW_PATTERNS = (
    "https://github.com/JackieZheng/",
    "https://jackiezheng.github.io/",
    "JackieZheng/gaokao-2027-notes",
    "JackieZheng/gaokao-2027-guide",
)


def site_url(owner):
    return "https://%s.github.io/%s/" % (owner.lower(), REPO)


def git_blob_sha(data):
    return hashlib.sha1(b"blob " + str(len(data)).encode() + b"\0" + data).hexdigest()


def collect():
    """读取发布文件（工作区当前内容），做脱敏检查，返回 (files, hits)。"""
    files = []
    for path in PUBLISH_FILES:
        fp = os.path.join(ROOT, path)
        if not os.path.exists(fp):
            die("缺少发布文件：%s" % fp)
        data = open(fp, "rb").read()
        if path.endswith(".md"):
            # 文本文件统一 LF，与 git 仓库存储惯例一致（避免 Windows 工作区 CRLF 污染线上）
            data = data.replace(b"\r\n", b"\n").replace(b"\r", b"\n")
        files.append((path, data))
    hits = []
    for path, data in files:
        text = data.decode("utf-8", "replace")
        for allow in ALLOW_PATTERNS:
            text = text.replace(allow, "")
        for pat in BAD_PATTERNS:
            if pat in text:
                hits.append("%s:%s" % (path, pat))
    return files, hits


def api(method, path, data=None, token=None):
    body = json.dumps(data, ensure_ascii=False).encode("utf-8") if data is not None else None
    req = urllib.request.Request(API + path, data=body, method=method)
    req.add_header("Accept", "application/vnd.github+json")
    req.add_header("User-Agent", "gaokao-guide-pages-publisher")
    req.add_header("X-GitHub-Api-Version", "2022-11-28")
    if token:
        req.add_header("Authorization", "Bearer " + token)
    if body is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=300) as r:
            raw = r.read().decode("utf-8")
            return r.status, (json.loads(raw) if raw.strip() else {})
    except urllib.error.HTTPError as e:
        raw = e.read().decode("utf-8", "replace")
        try:
            payload = json.loads(raw)
        except Exception:
            payload = {"message": raw[:300]}
        return e.code, payload
    except Exception as e:
        return 0, {"message": repr(e)}


def die(msg, payload=None):
    print("[FAIL] " + msg)
    if payload:
        print("       " + json.dumps(payload, ensure_ascii=False)[:400])
    sys.exit(1)


def publish(token, owner):
    code, me = api("GET", "/user", token=token)
    if code != 200:
        die("PAT 无效或权限不足（GET /user -> %s），请更换 PAT，勿用失效 token 重试推送" % code, me)
    owner = me["login"]
    uid = me.get("id")
    author = {
        "name": owner,
        "email": ("%s+%s@users.noreply.github.com" % (uid, owner)) if uid
                 else ("%s@users.noreply.github.com" % owner),
    }
    print("[OK] PAT 有效：账号 %s（提交邮箱用 noreply）" % owner)

    files, hits = collect()
    if hits:
        die("发布文件脱敏检查未通过：%s" % "、".join(hits))
    print("[OK] 脱敏检查通过（无本机路径 / 用户名 / 个人邮箱）")

    base = "/repos/%s/%s" % (owner, REPO)
    code, repo = api("GET", base, token=token)
    created = False
    if code == 404:
        code, repo = api("POST", "/user/repos", {
            "name": REPO, "private": False,
            "description": "《%s》网页版 —— 家长学生都能看懂的方法论手册，单页 HTML 在线阅读" % TITLE,
            "homepage": site_url(owner),
            "has_issues": False, "has_wiki": False, "has_projects": False,
            "auto_init": False,
        }, token=token)
        if code not in (200, 201):
            die("创建仓库失败（%s）" % code, repo)
        created = True
        print("[OK] 新建公开仓库：%s/%s" % (owner, REPO))
    elif code == 200:
        print("[OK] 复用已有仓库：%s/%s" % (owner, REPO))
    else:
        die("查询仓库失败（%s）" % code, repo)

    code, ref = api("GET", base + "/git/ref/heads/main", token=token)
    parent = ref.get("object", {}).get("sha") if code == 200 else None
    if parent is None:
        # 空仓库（auto_init=false）没有 Git 对象库，先用 Contents API 放一个最小文件产生首个 commit。
        code, init = api("PUT", base + "/contents/.nojekyll", {
            "message": "Initialize Pages site",
            "content": base64.b64encode(b"\n").decode("ascii"),
            "author": author, "committer": author,
        }, token=token)
        if code not in (200, 201):
            die("初始化空仓库失败（%s）" % code, init)
        code, ref = api("GET", base + "/git/ref/heads/main", token=token)
        parent = ref.get("object", {}).get("sha") if code == 200 else None
        if parent is None:
            die("初始化后仍读不到 main 分支（%s）" % code, ref)
        print("[OK] 空仓库已初始化 main 分支（初始化文件随后被最终 tree 覆盖）")

    tree = []
    for path, data in files:
        code, blob = api("POST", base + "/git/blobs", {
            "content": base64.b64encode(data).decode("ascii"), "encoding": "base64",
        }, token=token)
        if code not in (200, 201):
            die("上传 blob 失败：%s（%s）" % (path, code), blob)
        tree.append({"path": path, "mode": "100644", "type": "blob", "sha": blob["sha"]})
        print("[OK] 上传 %-14s %8.2f MB  sha=%s" % (path, len(data) / 1048576, blob["sha"][:10]))

    code, tr = api("POST", base + "/git/trees", {"tree": tree}, token=token)
    if code not in (200, 201):
        die("创建 tree 失败（%s）" % code, tr)

    idx_size = sum(len(d) for _, d in files) / 1048576
    payload = {
        "message": "Publish %s web edition (%s, %.2f MB)" % (TITLE, time.strftime("%Y-%m-%d"), idx_size),
        "tree": tr["sha"], "author": author, "committer": author,
    }
    if parent:
        payload["parents"] = [parent]
    code, cm = api("POST", base + "/git/commits", payload, token=token)
    if code not in (200, 201):
        die("创建 commit 失败（%s）" % code, cm)

    if parent:
        code, rr = api("PATCH", base + "/git/refs/heads/main", {"sha": cm["sha"]}, token=token)
    else:
        code, rr = api("POST", base + "/git/refs", {"ref": "refs/heads/main", "sha": cm["sha"]}, token=token)
        api("PATCH", base, {"default_branch": "main"}, token=token)
    if code not in (200, 201):
        die("更新 main 分支失败（%s）" % code, rr)
    print("[OK] main 分支已指向新提交 %s（%s）" % (cm["sha"][:10], "新建" if created else "更新"))

    # Pages 幂等：对已启用的仓库重复 POST 会返回 404，会让"文件已推送成功"被误判为失败。
    src = {"source": {"branch": "main", "path": "/"}}
    code, pg = api("GET", base + "/pages", token=token)
    if code == 200:
        cur = pg.get("source") or {}
        if cur.get("branch") != "main" or (cur.get("path") or "/") != "/":
            code2, pg2 = api("PATCH", base + "/pages", src, token=token)
            if code2 not in (200, 201, 204):
                die("更新 Pages 源失败（%s）" % code2, pg2)
            print("[OK] Pages 源已校正为 main / 根目录")
        else:
            print("[OK] Pages 已启用，源为 main / 根目录（无需重复创建）")
    else:
        code, pg = api("POST", base + "/pages", src, token=token)
        if code == 409:
            code, pg = api("PATCH", base + "/pages", src, token=token)
        if code not in (200, 201, 204):
            die("启用 Pages 失败（%s）" % code, pg)
    code, pg = api("GET", base + "/pages", token=token)
    print("[OK] Pages：status=%s  url=%s" % (pg.get("status"), pg.get("html_url") or site_url(owner)))

    # 权威校验：用 Git Data API 的 tree/blob sha 比对，不走有 CDN 缓存的 raw 域名
    code, remote = api("GET", base + "/git/trees/main?recursive=1", token=token)
    if code != 200:
        die("读取远端 tree 失败（%s）" % code, remote)
    remote_map = {x["path"]: x for x in remote.get("tree", []) if x.get("type") == "blob"}
    bad = []
    for path, data in files:
        item = remote_map.get(path)
        if not item or item.get("sha") != git_blob_sha(data):
            bad.append(path)
    extra = sorted(set(remote_map) - {p for p, _ in files})
    if bad or extra:
        die("远端内容校验不一致：缺失/不符=%s，多余=%s" % (bad, extra))
    print("[OK] 远端校验：%d 个文件 blob sha 全部一致，无多余文件" % len(files))

    print("\n===== 发布完成 =====")
    print("仓库：https://github.com/%s/%s" % (owner, REPO))
    print("站点：%s" % site_url(owner))
    print("姊妹篇《指北》：%s" % SISTER_URL)
    print("提示：Pages 首次构建通常需 1–2 分钟；本仓库为 public，页面可被搜索引擎收录。")


def fix_history(token):
    """把 main 历史收拢为单一 root commit，清除初始化提交里的个人邮箱。

    内容不变（复用同一个 tree），只是让含个人邮箱的提交从默认分支不可达。
    不可逆：改写默认分支历史，请先备份（如导出 tree sha）。
    """
    code, me = api("GET", "/user", token=token)
    if code != 200:
        die("PAT 无效（%s）" % code, me)
    owner, uid = me["login"], me.get("id")
    author = {
        "name": owner,
        "email": ("%s+%s@users.noreply.github.com" % (uid, owner)) if uid
                 else ("%s@users.noreply.github.com" % owner),
    }
    base = "/repos/%s/%s" % (owner, REPO)
    code, ref = api("GET", base + "/git/ref/heads/main", token=token)
    if code != 200:
        die("读取 main ref 失败（%s）" % code, ref)
    code, cm = api("GET", base + "/git/commits/" + ref["object"]["sha"], token=token)
    if code != 200:
        die("读取当前提交失败（%s）" % code, cm)
    code, new = api("POST", base + "/git/commits", {
        "message": cm["message"], "tree": cm["tree"]["sha"],
        "author": author, "committer": author,
    }, token=token)
    if code not in (200, 201):
        die("创建 root 提交失败（%s）" % code, new)
    code, rr = api("PATCH", base + "/git/refs/heads/main",
                   {"sha": new["sha"], "force": True}, token=token)
    if code != 200:
        die("更新 main 分支失败（%s）" % code, rr)
    code, commits = api("GET", base + "/commits?per_page=20", token=token)
    emails = [c["commit"]["author"]["email"] for c in commits] if isinstance(commits, list) else []
    personal = [e for e in emails if "noreply.github.com" not in e]
    if personal:
        die("仍存在非 noreply 邮箱：%s" % personal)
    print("[OK] main 历史已收拢为 1 个 root 提交 %s，作者邮箱均为 noreply" % new["sha"][:10])
    print("[OK] 内容未变（复用同一 tree）；Pages 将随 ref 更新自动重新构建")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true", help="不联网，只核对文件清单、大小与脱敏")
    ap.add_argument("--fix-history", action="store_true",
                    help="把仓库历史收拢为单一 noreply root 提交（清除初始化提交里的个人邮箱，不可逆）")
    args = ap.parse_args()

    files, hits = collect()
    print("===== 发布内容（仓库 %s，public，main 根目录 Pages）=====" % REPO)
    for path, data in files:
        print("  %-14s %9.2f MB  blob=%s" % (path, len(data) / 1048576, git_blob_sha(data)[:10]))
    print("  脱敏：%s" % ("命中 " + "、".join(hits) if hits else "通过（无本机路径 / 用户名 / 个人邮箱）"))
    print("  站点：%s" % site_url(FALLBACK_OWNER))
    print("  姊妹篇《指北》：%s" % SISTER_URL)

    if args.dry_run:
        print("\n[DRY-RUN] 未联网、未创建仓库、未推送。")
        return
    if hits:
        die("脱敏检查未通过，拒绝发布：%s" % "、".join(hits))
    token = os.environ.get("GAOKAO_PAGES_PAT", "").strip()
    if not token:
        die("未找到环境变量 GAOKAO_PAGES_PAT（PAT 不写入文件，仅从环境变量读）")
    if args.fix_history:
        fix_history(token)
        return
    publish(token, FALLBACK_OWNER)


if __name__ == "__main__":
    main()
