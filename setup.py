#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
一键把 Windows RDP workflow 部署到 GitHub 并启动，自动取回 ngrok 地址。

用法：
  export GH_TOKEN=ghp_xxx          # GitHub classic PAT，勾 repo + workflow
  export NGROK_TOKEN=2abc...       # ngrok authtoken
  export RDP_PASSWORD='Abc123!xyz' # 可选，不填自动生成
  export REPO_NAME=rdp-win         # 可选
  python3 setup.py
"""
import base64
import json
import os
import random
import string
import subprocess
import sys
import time
import zipfile
import io

import requests
from nacl import encoding, public

API = "https://api.github.com"
HERE = os.path.dirname(os.path.abspath(__file__))


def die(msg):
    print("\n[失败] " + msg)
    sys.exit(1)


def gen_password(n=16):
    alphabet = string.ascii_letters + string.digits + "!@#%^*_-+="
    while True:
        p = "".join(random.choice(alphabet) for _ in range(n))
        if (any(c.islower() for c in p) and any(c.isupper() for c in p)
                and any(c.isdigit() for c in p) and any(c in "!@#%^*_-+=" for c in p)):
            return p


def call(method, path, token, **kw):
    url = path if path.startswith("http") else API + path
    h = {
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
    }
    h.update(kw.pop("headers", {}))
    r = requests.request(method, url, headers=h, timeout=40, **kw)
    return r


def put_secret(token, owner, repo, name, value):
    r = call("GET", f"/repos/{owner}/{repo}/actions/secrets/public-key", token)
    if r.status_code != 200:
        die(f"拿不到仓库公钥（HTTP {r.status_code}）：{r.text[:300]}")
    key = r.json()
    pk = public.PublicKey(key["key"].encode("utf-8"), encoding.Base64Encoder())
    sealed = public.SealedBox(pk).encrypt(value.encode("utf-8"))
    enc = base64.b64encode(sealed).decode("utf-8")
    r = call("PUT", f"/repos/{owner}/{repo}/actions/secrets/{name}", token,
             json={"encrypted_value": enc, "key_id": key["key_id"]})
    if r.status_code not in (201, 204):
        die(f"写入 secret {name} 失败（HTTP {r.status_code}）：{r.text[:300]}")
    print(f"  · secret {name} 已写入")


def main():
    token = os.environ.get("GH_TOKEN", "").strip()
    ngrok_token = os.environ.get("NGROK_TOKEN", "").strip()
    pwd = os.environ.get("RDP_PASSWORD", "").strip() or gen_password()
    repo = os.environ.get("REPO_NAME", "rdp-win").strip()

    if not token:
        die("缺少 GH_TOKEN")
    if not ngrok_token:
        die("缺少 NGROK_TOKEN（ngrok 后台 Dashboard → Your Authtoken）")

    print("[1/6] 校验 GitHub 账号 …")
    r = call("GET", "/user", token)
    if r.status_code != 200:
        die(f"token 无效（HTTP {r.status_code}）：{r.text[:200]}")
    owner = r.json()["login"]
    print(f"  账号：{owner}")

    print(f"[2/6] 创建公开仓库 {owner}/{repo} …")
    r = call("POST", "/user/repos", token,
             json={"name": repo, "private": False, "auto_init": True,
                   "description": "temporary windows rdp sandbox"})
    if r.status_code == 201:
        print("  已创建")
    elif r.status_code == 422:
        print("  仓库已存在，直接复用")
    else:
        die(f"创建仓库失败（HTTP {r.status_code}）：{r.text[:300]}")

    print("[3/6] 推送 workflow …")
    wf = os.path.join(HERE, ".github", "workflows", "rdp.yml")
    if not os.path.exists(wf):
        die("找不到 .github/workflows/rdp.yml")
    remote = f"https://{token}@github.com/{owner}/{repo}.git"
    def run(cmd):
        p = subprocess.run(cmd, cwd=HERE, capture_output=True, text=True)
        if p.returncode != 0:
            die(f"git 失败：{' '.join(cmd[:3])}\n{p.stderr[-500:]}")
        return p.stdout

    run(["git", "-c", "user.email=bot@local", "-c", "user.name=bot",
         "add", "-A"])
    run(["git", "-c", "user.email=bot@local", "-c", "user.name=bot",
         "commit", "-m", "add rdp workflow", "--allow-empty"])
    subprocess.run(["git", "remote", "remove", "origin"], cwd=HERE,
                   capture_output=True)
    run(["git", "remote", "add", "origin", remote])
    run(["git", "push", "-f", "-u", "origin", "HEAD:main"])
    print("  已推送")

    print("[4/6] 写入 secrets …")
    put_secret(token, owner, repo, "NGROK_TOKEN", ngrok_token)
    put_secret(token, owner, repo, "RDP_PASSWORD", pwd)

    print("[5/6] 触发 workflow …")
    r = call("POST", f"/repos/{owner}/{repo}/actions/workflows/rdp.yml/dispatches",
             token, json={"ref": "main", "inputs": {"minutes": "335"}})
    if r.status_code not in (204, 201):
        die(f"触发失败（HTTP {r.status_code}）：{r.text[:300]}")
    print("  已在 main 上触发")

    print("[6/6] 等待 runner 启动并抓取 ngrok 地址（最多 6 分钟）…")
    run_id = None
    deadline = time.time() + 90
    while time.time() < deadline:
        time.sleep(8)
        r = call("GET", f"/repos/{owner}/{repo}/actions/runs?per_page=5", token)
        runs = r.json().get("workflow_runs", [])
        cand = [x for x in runs if x.get("name") == "rdp"]
        if cand:
            run_id = cand[0]["id"]
            print(f"  run #{cand[0]['run_number']} 状态：{cand[0]['status']}")
            if cand[0]["status"] in ("in_progress", "completed"):
                break
    if not run_id:
        die("没找到 workflow run，去 Actions 页面看一眼")

    host = port = None
    deadline = time.time() + 360
    while time.time() < deadline:
        r = call("GET", f"/repos/{owner}/{repo}/actions/runs/{run_id}/jobs", token)
        jobs = r.json().get("jobs", [])
        if jobs and jobs[0]["status"] == "completed":
            print("  job 已结束，抓日志 …")
        r = call("GET", f"/repos/{owner}/{repo}/actions/runs/{run_id}/logs", token)
        if r.status_code == 200:
            try:
                z = zipfile.ZipFile(io.BytesIO(r.content))
                for n in z.namelist():
                    if "ngrok" in n.lower():
                        txt = z.read(n).decode("utf-8", "ignore")
                        for line in txt.splitlines():
                            if "RESULT_HOST=" in line:
                                host = line.split("RESULT_HOST=")[1].strip()
                            if "RESULT_PORT=" in line:
                                port = line.split("RESULT_PORT=")[1].strip()
            except Exception as e:
                print("  日志解压异常：", e)
        if host and port:
            break
        time.sleep(12)
        print("  …仍在等待隧道就绪")

    print("\n" + "=" * 46)
    if host and port:
        print("连上了！手机 Windows App 里填：")
        print(f"  地址：{host}")
        print(f"  端口：{port}")
        print(f"  用户：runneradmin")
        print(f"  密码：{pwd}")
        print(f"\n地址每次运行都会变；这次约 5.5 小时后自动销毁。")
    else:
        print("还没抓到地址，去这里看日志：")
        print(f"  https://github.com/{owner}/{repo}/actions/runs/{run_id}")
        print(f"  密码：{pwd}")
    print("=" * 46)


if __name__ == "__main__":
    main()
