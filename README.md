# 免费 Windows 桌面（GitHub Actions + ngrok）

不要信用卡，一个 GitHub 账号即可。每次运行给一台 4 核 16G 的 Windows Server，
最长约 5.5 小时，到点自动销毁，想再用就重新触发一次。

## 需要准备两串东西

### 1. GitHub Token
1. 手机浏览器打开 `https://github.com/settings/tokens`
2. Generate new token → **Generate new token (classic)**
3. Note 随便写（如 `rdp`），Expiration 选 **7 days**
4. 勾选权限：`repo`（整组）、`workflow`
5. Generate token，复制 `ghp_` 开头那串

### 2. ngrok Authtoken
1. 打开 `https://dashboard.ngrok.com/signup`，用邮箱注册（不要信用卡）
2. 登录后进 `Your Authtoken`，复制那串

## 一键跑

```bash
cd /root/workspace/gh-rdp
export GH_TOKEN=ghp_你的token
export NGROK_TOKEN=你的ngrok_token
python3 setup.py
```

脚本会：建公开仓库 → 推 workflow → 写 secrets → 触发运行 → 等约 2 分钟 →
打印 `地址 / 端口 / 用户 / 密码`。

## 手机连接

装微软的 **Windows App**（Play 商店，Microsoft 出品，就是原来的 Remote Desktop），
添加 PC：

| 字段 | 值 |
|---|---|
| PC 名称 | 脚本打印的地址（如 `5.tcp.ngrok.io`） |
| 用户账户 | `runneradmin` |
| 密码 | 脚本打印的密码 |

端口如果客户端不让你单独填，就写成 `5.tcp.ngrok.io:12345`。

## Amnezia VPN

安卓同一时刻只能有一个 VPN 在跑，所以这里**不要**用 Tailscale（网上那些
「Free RDP 6 HOURS」仓库都是 Tailscale，会把 Amnezia 顶掉）。本方案用 ngrok，
全程只占一个 VPN 通道。

- Amnezia 连上节点，全局模式
- 分应用代理模式下，把 **Windows App** 和浏览器都加进去
- 连不上先把 Amnezia 的 DNS 改成 `1.1.1.1`

## 注意

- 每次重新运行，ngrok 地址都会变，以日志 / 脚本输出为准
- 6 小时是 GitHub 单 job 硬上限，无法突破
- 3389 暴露在公网会被扫描，密码别设弱的；用完可以手动 Cancel 掉 run
- 机器上装的东西不会保留，重要数据别放
- 公开仓库跑这种用途属于灰色地带，别高频反复触发，账号可能被限
