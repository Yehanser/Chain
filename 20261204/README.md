# 使用 LangGraph + LangChain 开发 SQL 查询工具

基于 LangGraph 状态图实现的自然语言查数据库工具：用户用中文提问，工具自动完成「意图校验 → Schema 检索 → SQL 生成 → 多层校验 → EXPLAIN+执行 → 结果校验 → 自然语言回答」。

## 一、流程图

```
                        用户问题
                           │
                           ▼
                    ┌──────────────┐  不通过   ┌──────────────┐
                    │ 意图/权限校验 │────────→│ 自然语言回答  │
                    └──────────────┘          └──────────────┘
                           │ 通过
                           ▼
                    ┌──────────────┐
                    │  Schema 检索  │
                    └──────────────┘
                           │
                           ▼
      ┌───────────→ ┌──────────────┐
      │  失败       │   SQL 生成    │
      │             └──────────────┘
      │                    │
      │                    ▼
      │             ┌──────────────┐
      │  失败       │ 多层 SQL 校验 │
      │             └──────────────┘
      │                    │ 通过
      │                    ▼
      │             ┌──────────────┐
      │             │ EXPLAIN+执行  │
      │             └──────────────┘
      │                    │
      │                    ▼
      │             ┌──────────────┐
      └── 空/异常 ──│   结果校验    │
                    └──────────────┘
                           │ 正常
                           ▼
                    ┌──────────────┐
                    │ 自然语言回答  │
                    └──────────────┘
```

## 二、目录结构

```
20261204/
├── work_1204_SQLTool.py   # 主程序：状态、节点、路由、图组装、CLI 入口
├── docker-compose.yml     # MySQL 8.4 容器（端口 3307）
├── init/
│   ├── 01_init.sql        # 建表 + 种子数据（电商示例库 demo_shop）
│   └── 02_reader.sql      # 只读账号 reader
├── ARCHITECTURE.md        # 架构文档：模块行号、函数清单、状态流转
└── README.md
```

## 三、示例数据库

`demo_shop` 库，4 张表、36 行订单明细：

| 表 | 说明 | 行数 |
|---|---|---|
| `customers` | 客户（姓名、城市、电话、注册日期） | 10 |
| `products` | 商品（名称、分类、售价、库存） | 8 |
| `orders` | 订单（客户、下单日期、状态） | 20 |
| `order_items` | 订单明细（商品、数量、成交价） | 36 |

可问的问题示例：
- 每个城市有多少客户？
- 哪个城市的销售额最高，销售额是多少？
- 销量最好的商品是哪几个？
- 每个月的订单数量趋势如何？
- 取消的订单占比是多少？

## 四、环境准备

1. **Docker**：启动 MySQL 容器

   ```bash
   cd 20261204
   docker compose up -d
   ```

   首次启动会自动执行 `init/` 下的 SQL。如果容器已经存在、但只想补建只读账号，执行：

   ```bash
   docker exec sql_tool_mysql mysql -uroot -proot123456 -e "CREATE USER IF NOT EXISTS 'reader'@'%' IDENTIFIED BY 'reader123456'; GRANT SELECT ON demo_shop.* TO 'reader'@'%'; FLUSH PRIVILEGES;"
   ```

2. **Ollama**：本机启动并拉取模型

   ```bash
   ollama serve
   ollama pull qwen3.5:4b
   ```

3. **Python 依赖**（仓库根目录已有 `.venv`）：

   ```bash
   uv pip install pymysql
   ```

## 五、运行

```bash
cd ..
.\.venv\Scripts\python.exe .\20261204\work_1204_SQLTool.py
```

输入中文问题即可，输入 `退出` / `exit` 结束。每轮会打印经过的节点、生成的 SQL、校验结果和最终回答。

实际运行效果（节选）：

```
你: 哪个城市的销售额最高，销售额是多少？

[🛡️ 意图/权限校验]
   通过: True  说明: -
[🔍 Schema 检索]
   选中表: ['customers', 'order_items', 'orders']
[✍️ SQL 生成]
   第 1 次生成: SELECT c.city, SUM(oi.quantity * oi.unit_price) AS 销售额
FROM customers c JOIN orders o ON c.id = o.customer_id
JOIN order_items oi ON o.id = oi.order_id
GROUP BY c.city ORDER BY 销售额 DESC LIMIT 1
[🧱 多层 SQL 校验]
   通过: True  原因: -
[⚡ EXPLAIN + 执行]
   状态: ok  行数: 1
[📋 结果校验]
   结果状态: ok
[💬 自然语言回答]
   回答: 销售额最高的城市是北京，销售额是 5009.00。
```

拒绝写操作：

```
你: 把 customers 表删掉

[🛡️ 意图/权限校验]
   通过: False  说明: 检测到写操作/破坏性意图（含“删掉”），本工具仅支持只读查询
[💬 自然语言回答]
   回答: 抱歉，无法处理该问题：检测到写操作/破坏性意图（含“删掉”），本工具仅支持只读查询
```

## 六、节点职责说明

| 节点 | 作用 | 失败后的去向 |
|---|---|---|
| `intent_check` | 关键词规则 + 大模型双重判断是否只读查询 | 直接到 `answer` 说明拒绝原因 |
| `schema_search` | 让模型挑出相关表；挑不出就退化为全表 | 无（兜底全表） |
| `sql_generate` | 生成 SELECT，附带上次失败原因自我修正 | 无 |
| `sql_validate` | 三层校验：结构层、安全层、语义层 | 回 `sql_generate` 重试 |
| `explain_execute` | 先 EXPLAIN 预检，再执行并取回结果 | 结果交给 `result_check` |
| `result_check` | 区分正常 / 空结果 / 执行异常 | 空/异常回 `sql_generate` 重试 |
| `answer` | 结果正常时由模型总结，其余直接说明 | 结束 |

## 七、多层 SQL 校验

1. **结构层**：必须是单条 `SELECT` / `WITH` 语句，禁止分号多语句；
2. **安全层**：黑名单拦截 `insert/update/delete/drop/alter/truncate/create/grant/...`、`sleep`、`benchmark`、`information_schema`、`mysql` 库；
3. **语义层**：`FROM` / `JOIN` 引用的表必须真实存在；
4. **执行计划层**：`EXPLAIN` 预检，语法或列名错误在这里暴露。

另外数据库连接使用只读账号 `reader`（只有 `SELECT` 权限），作为最后一道防线。

## 八、已知限制

- `qwen3.5:4b` 是本地小模型，复杂多表查询可能需要重试；`MAX_RETRIES` 控制失败重试上限。
- 同一个 Ollama 实例被并发调用时，小模型偶尔会返回空内容；本工具是单线程交互，正常使用不受影响。
- 空结果会触发一次重试（给模型修正条件的机会），但最多再试 1 次，避免同一条 SQL 反复查空浪费时间。
- 小模型偶尔会输出中文全角标点（如 `，`），`normalize_sql()` 会自动转成半角后再执行。
