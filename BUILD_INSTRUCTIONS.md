# 如何生成 APK 安装包 (云端构建指南)

本文件夹包含了构建 Android APK 所需的所有配置文件。您不需要在本地安装复杂的开发环境，只需使用 GitHub 的免费云构建服务即可。

## 第一步：准备代码

您当前的文件夹 `APK_Source` 已经包含了以下必要文件：

1.  `main.py`: 应用程序源代码 (即之前的 `mobile_port_tester.py`)。
2.  `requirements.txt`: 依赖说明。
3.  `.github/workflows/build.yml`: 告诉 GitHub 如何构建 APK 的配置文件。

## 第二步：上传到 GitHub

1.  登录您的 [GitHub](https://github.com/) 账号。
2.  创建一个新的仓库 (Repository)，例如命名为 `robot-tester-mobile`。
3.  将 `APK_Source` 文件夹内的 **所有内容** 上传到该仓库的根目录。
    - **注意**: 确保 `.github` 文件夹也被正确上传（它是隐藏文件夹，至关重要）。

## 第三步：等待构建

1.  上传完成后，点击仓库页面的 **Actions** 标签页。
2.  您应该能看到一个名为 "Build Android APK" 的工作流正在运行 (黄色圆圈转动)。
3.  等待约 3~5 分钟。

## 第四步：下载 APK

1.  当工作流变成绿色对勾 ✅ 时，点击该次构建记录。
2.  在页面底部的 **Artifacts** 区域，您会看到一个名为 `RobotTester-APK` 的文件。
3.  点击下载，解压后即可得到 `app-release.apk`。
4.  发送到手机安装即可！

## (可选) 进阶配置

如果需要修改应用名称或图标：

1.  **应用名称**: 修改 `.github/workflows/build.yml` 文件中 `flet build apk --product "RobotTester"` 引号内的文字。
2.  **应用图标**: 在仓库根目录上传一张 `icon.png` 图片。
