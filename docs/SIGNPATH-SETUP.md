# 给 exe 申请免费代码签名（SignPath Foundation）

[SignPath Foundation](https://signpath.org/) 免费给开源项目签名：证书发给 SignPath Foundation（不需要你的身份证明），
签过名的 exe 在 Windows 里显示发布者 “SignPath Foundation”，而不是“未知发布者”。

> 签名不能保证 SmartScreen 的蓝色“Windows 已保护你的电脑”马上消失：微软还要看这个证书和文件积累的下载信誉
> （[微软的说明](https://learn.microsoft.com/windows/apps/package-and-deploy/smartscreen-reputation)）。
> 但签名之后每个新版本都能沿用同一个证书的信誉，不会像现在这样每个版本都从零开始。

仓库这边已经准备好的（不用你动）：

- 许可证：MIT（[LICENSE](../LICENSE)），符合 OSI 开源许可证要求。
- 构建：GitHub Actions 在 GitHub 自己的 Windows 机器上从源码打包（[build.yml](../.github/workflows/build.yml)），依赖版本固定在 [build-constraints.txt](../packaging/build-constraints.txt)。
- exe 里写了产品名称 `ARAM Hextech Helper` 和版本号，构建时会检查。
- 签名步骤已经写在 build.yml 里，**没设置下面第 4 步的变量之前不会运行**，发布照常是未签名的。
- 代码签名政策和隐私政策：[CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md)，README 首页和每次发布的说明里都有链接。
- SignPath 用的签名配置：[packaging/signpath/artifact-configuration.xml](../packaging/signpath/artifact-configuration.xml)。

## 你要做的

### 1. 申请前

1. 给 GitHub 账号打开两步验证：<https://github.com/settings/security> →“Two-factor authentication”。SignPath 要求所有成员都开（代码签名政策里也写了已开启）。
2. 合并这个 PR（SignPath 审核时会看 main 上的代码签名政策和 README）。
3. （建议）给已经发布的 v0.3.1 补上代码签名政策的链接：打开 <https://github.com/HHCreator/aram-hextech-helper/releases/tag/v0.3.1>，点右上角铅笔图标编辑，在说明最后加一行，保存：

   ```
   代码签名政策 / [Code signing policy](https://github.com/HHCreator/aram-hextech-helper/blob/main/docs/CODE_SIGNING_POLICY.md)
   ```

   SignPath 要求下载页上也能看到 “Code signing policy”。以后的新版本发布时会自动加上这一行。

### 2. 提交申请

打开 <https://signpath.org/apply> 填表（英文）。表里可能问到的信息：

| 项目 | 填什么 |
|---|---|
| Project name | `ARAM Hextech Helper`（要和 exe 里的产品名称一致） |
| Repository / homepage | `https://github.com/HHCreator/aram-hextech-helper` |
| Download page | `https://github.com/HHCreator/aram-hextech-helper/releases` |
| License | MIT |
| Code signing policy | `https://github.com/HHCreator/aram-hextech-helper/blob/main/docs/CODE_SIGNING_POLICY.md` |
| Build system | GitHub Actions（GitHub-hosted runners） |
| What to sign | Two PE files, `AramHexHelper.exe` and `TftHelper.exe` (PyInstaller apps in one folder, built from source in GitHub Actions) |

项目介绍可以直接用这段：

> ARAM Hextech Helper is a small open-source Windows tool for League of Legends' ARAM: Mayhem mode.
> During champion select it shows champion tiers from the public ARAMKit statistics, using the League client's local read-only API.
> In game it reads the hextech augment choices on screen with local OCR and shows each augment's win rate for the current champion.
> It never modifies game files or game memory, sends no input to the game, needs no admin rights, and sends no personal data.

之后等 SignPath Foundation 回复（可能要几天到几周）。他们可能会问问题或要求改代码签名政策，把邮件发给我就行。

### 3. 审核通过后：在 SignPath 里设置

SignPath 会给你开一个组织（Organization）。登录 <https://app.signpath.io>，**先给 SignPath 账号也打开两步验证**，然后（网页上的名字可能略有不同）：

1. 项目（Project）里关联 **GitHub.com** 这个 Trusted Build System。可以顺便安装 [SignPath 的 GitHub App](https://github.com/apps/signpath)，只授权这个仓库。
2. **Artifact configuration**：新建一个，把 [artifact-configuration.xml](../packaging/signpath/artifact-configuration.xml) 的全部内容粘进去，设为默认（default）。如果 SignPath 已经帮你建好了，对照一下内容就行。
3. **Signing policy**：记下它的 slug（通常是 `release-signing`）。批准人（Approver）是你自己。
4. 建一个给 GitHub Actions 用的 CI 用户（或者用你自己的账号），给它这个签名策略的 **Submitter** 权限，生成一个 **API token**，复制下来（只显示一次）。
5. 记下组织 ID（Organization ID，一串 GUID，在组织设置或网址里）和项目的 slug。

### 4. 在 GitHub 仓库里填密钥和变量

打开 <https://github.com/HHCreator/aram-hextech-helper/settings/secrets/actions>：

- **Secrets** 标签页 → New repository secret：
  - `SIGNPATH_API_TOKEN` = 第 3 步的 API token
- **Variables** 标签页 → New repository variable：
  - `SIGNPATH_ORGANIZATION_ID` = 组织 ID
  - `SIGNPATH_PROJECT_SLUG` = 项目 slug（填了这个，签名才会启用）
  - `SIGNPATH_SIGNING_POLICY_SLUG` = 签名策略 slug（是 `release-signing` 的话可以不填）

### 5. 先试一次（不发布）

打开 <https://github.com/HHCreator/aram-hextech-helper/actions/workflows/build.yml> → 右边 “Run workflow” → 勾上“也交给 SignPath 签名” → Run。
打包完（约 10 分钟）SignPath 会出现一个等待批准的签名请求（一般也会发邮件），在 SignPath 网页上点 **Approve**。
跑完后在这次运行的页面下载 `AramHexHelper-win64-signed`，右键 exe → 属性 →“数字签名”，应该能看到 SignPath Foundation。

### 6. 以后发布新版本

和以前一样推送标签（`git tag vX.Y.Z <提交>`，`git push origin vX.Y.Z`），然后**在 1 小时内到 SignPath 点 Approve**。
批准后才会发布，zip 里就是签过名的 exe，发布说明末尾会自动加上签名说明和代码签名政策链接。
超过 1 小时没批准，这次发布会失败；在 Actions 里点 “Re-run failed jobs” 会重新提交一次签名请求，再批准就行。

想暂时停用签名：把变量 `SIGNPATH_PROJECT_SLUG` 删掉，发布就回到未签名。
