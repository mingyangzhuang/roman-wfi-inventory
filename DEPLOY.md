# Roman WFI 清单部署方案

建议新建独立仓库 roman-wfi-inventory。本目录没有启用远程任务。以下文件均按仓库根目录布局。

1. main 分支仅放 inventory.py、refresh.py、pointings.py、programs.js、psf_list.py、test_inventory.py、README.md 和 DEPLOY.md。不要把整个 Roman 目录上传。先将 pages.yml.example 保留为草案。
2. 单独建立 inventory-state 分支。首次仅放 postfocus/inventory.sqlite3、postfocus/exposures.json、postfocus/centers/*.json、postfocus/query.json。它们是公开元数据生成的快照。在公开仓库里这个分支也公开。不要放私有笔记、科学图像或凭据。此分支需要允许 Actions 写入。定期观察 SQLite 历史体积，历史较大时可迁移为按日分片。
3. Settings → Pages → Source 选 GitHub Actions。将 pages.yml.example 复制为 main 的 .github/workflows/pages.yml。先去掉 schedule 段，手动运行 daily。检查两项 job、网页和下载文件，确认 gaps.csv 仅一行，核对最新曝光、更新量、PID 1043 的细分和筛选。首次运行成功后恢复 schedule。
4. 每日计划 06:17 UTC 执行一次 auto。周一回看 15 个完整 UTC 日，每月 1 日优先回查前两个完整自然月，其余日回看 3 天。最早从 2026-10-13 开始。运行延迟时以实际运行日为准。可手动选择 full 补跑。公开入库可能滞后，旧日期也可能再改变。调度结束点是当日 UTC 零点，不包含当天。
5. 成功后仅发布静态 HTML、汇总与明细 CSV 和刷新状态。部署地址通常是 https://OWNER.github.io/roman-wfi-inventory/ 。失败时查看 Actions 日志，修复后重跑。查询失败不会更新远程快照或替换线上网页。若仅部署失败，可重新运行失败的 deploy job。若发布内容有误，先暂停计划，恢复已知良好的状态分支提交和代码，再验证并部署。
6. 生成的页面无外部运行依赖。GitHub 版不需要本机 commissioning_inventory 目录，旧版基于 STScI 访次坐标的 compact.csv 不在发布清单内。

参考 [Pages 自定义工作流](https://docs.github.com/en/pages/getting-started-with-github-pages/using-custom-workflows-with-github-pages) 和 [Actions 调度](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows#schedule)。
