# 🗄️ 前端转 AI 全栈：SQL 从零入门到工业级实战全指南

> **专为前端工程师与 AI 应用开发者定制**：
> 1. **零隔阂心智迁移**：全程用你最熟悉的 JavaScript / TypeScript 数组与对象操作（`filter`、`map`、`sort`、`slice`、`reduce`）对标 SQL 语法，一眼看懂本质，同时精准点破 SQL 与 JS 最容易踩坑的差异（执行顺序、`NULL` 三值逻辑、多表连接陷阱）。
> 2. **直接联动你的本地项目练手**：全篇示例直接采用本工作区 `01_nl2sql_bi_copilot/backend/ecommerce_bi.db`（电商 4 张表）与 `enterprise-ai-project`（MySQL 生产表）的真实表结构，所有查询均可直接复制运行。
> 3. **全栈 + AI 双视角覆盖**：从基础增删改查、多表 `JOIN`、`GROUP BY`、子查询、`WITH`（CTE）、**窗口函数**，一直讲到**事务防超卖、索引调优、SQL 防注入与 Text-to-SQL 工程规范**。

---

## 目录

1. [前端视角秒懂关系型数据库 & SQL 执行顺序铁律](#1-前端视角秒懂关系型数据库--sql-执行顺序铁律)
2. [DDL：表结构设计与字段类型选型规范（MySQL vs SQLite）](#2-ddl表结构设计与字段类型选型规范mysql-vs-sqlite)
3. [DML：数据增删改（INSERT / UPDATE / DELETE）与防删库保命守则](#3-dml数据增删改insert--update--delete与防删库保命守则)
4. [DQL 单表查询全语法精讲（WHERE / NULL 陷阱 / CASE WHEN / 分页）](#4-dql-单表查询全语法精讲where--null-陷阱--case-when--分页)
5. [聚合函数与分组统计（GROUP BY + HAVING 报表核心）](#5-聚合函数与分组统计group-by--having-报表核心)
6. [多表关联查询（JOIN 全家桶与 ON vs WHERE 致命陷阱）](#6-多表关联查询join-全家桶与-on-vs-where-致命陷阱)
7. [子查询与 WITH 公共表表达式（CTE：像写 const 变量一样拆解复杂 SQL）](#7-子查询与-with-公共表表达式cte像写-const-变量一样拆解复杂-sql)
8. [窗口函数（Window Functions：大厂面试与高阶 BI 分析分水岭）](#8-窗口函数window-functions大厂面试与高阶-bi-分析分水岭)
9. [高频内置函数速查手册（字符串 / 日期 / 数值 / JSON 方言对照）](#9-高频内置函数速查手册字符串--日期--数值--json-方言对照)
10. [事务（ACID）、行锁与高并发库存防超卖实战](#10-事务acid行锁与高并发库存防超卖实战)
11. [B+ 树索引原理、7 大索引失效场景与 EXPLAIN 慢查询调优](#11-b-树索引原理7-大索引失效场景与-explain-慢查询调优)
12. [AI 应用开发专属 SQL 规范 & 本地数据库 6 道实战练习题（附答案）](#12-ai-应用开发专属-sql-规范--本地数据库-6-道实战练习题附答案)

---

## 1. 前端视角秒懂关系型数据库 & SQL 执行顺序铁律

### 1.1 把数据库概念翻译成 TypeScript

| 数据库术语 | 前端 TS / JS 精准对标 | 示例（对应 `ecommerce_bi.db`） |
| --- | --- | --- |
| **Database（数据库）** | 一个完整的后端状态仓库（Store） | `ecommerce_bi` / `enterprise_ai_prod` |
| **Table（数据表）** | 一个强类型的对象数组 `Order[]` | `customers`、`products`、`orders`、`order_items` |
| **Column / Field（列/字段）** | TS `interface Order` 里的属性名与类型 | `total_amount: number`、`status: 'completed' \| 'refunded'` |
| **Row / Record（行/记录）** | 数组里的某一个具体对象 `{ id: 1, ... }` | 一笔具体的订单记录 |
| **Primary Key（主键 `PK`）** | 全局唯一且不可为空的 `id`（相当于 React `key`） | `orders.id` |
| **Foreign Key（外键 `FK`）** | 存另一个表对象的引用 ID（范式化关联） | `orders.customer_id` 指向 `customers.id` |
| **Index（索引）** | 提前建好的 `Map<key, Row>` 查找目录 | 给 `customer_id` 或 `order_month` 建索引加速检索 |

### 1.2 SQL 的四大分类（面试常问缩写）

1. **DQL（Data Query Language，数据查询语言）** —— **占比 80% 最核心**：`SELECT`（查数据、出报表、Text-to-SQL 全靠它）。
2. **DML（Data Manipulation Language，数据操作语言）** —— 业务增删改：`INSERT`（增）、`UPDATE`（改）、`DELETE`（删）。
3. **DDL（Data Definition Language，数据定义语言）** —— 管表结构：`CREATE TABLE`（建表）、`ALTER TABLE`（改字段/加索引）、`DROP TABLE`（删表）、`TRUNCATE`（清空表）。
4. **TCL / DCL（事务与权限控制语言）** —— 管安全与原子性：`BEGIN / START TRANSACTION`、`COMMIT`、`ROLLBACK`、`GRANT`、`REVOKE`。

---

### 1.3 【第一铁律】SQL 的“书写顺序” vs 引擎“真实执行顺序”

前端写 JS 链式调用是**按执行顺序从左往右写**的：
```ts
orders
  .filter(o => o.status === 'completed')         // 1. 先过滤行 (WHERE)
  .reduce(/* 按 city 分组汇总金额 */)             // 2. 分组聚合 (GROUP BY)
  .filter(g => g.revenue > 50000)                // 3. 过滤分组结果 (HAVING)
  .map(g => ({ city: g.city, revenue: g.rev }))  // 4. 挑选输出字段并起别名 (SELECT)
  .sort((a, b) => b.revenue - a.revenue)         // 5. 排序 (ORDER BY)
  .slice(0, 5);                                  // 6. 分页截取 (LIMIT)
```

但 SQL 的语法要求你**把 `SELECT` 写在最前面**，而数据库底层实际执行的先后顺序完全不同！

```mermaid
flowchart LR
    S1["1. FROM 与 JOIN (拼好底表)"] --> S2["2. WHERE (逐行初筛)"]
    S2 --> S3["3. GROUP BY (按维度分组)"]
    S3 --> S4["4. HAVING (筛掉不合格的组)"]
    S4 --> S5["5. SELECT (计算表达式与 AS 别名)"]
    S5 --> S6["6. DISTINCT (结果去重)"]
    S6 --> S7["7. ORDER BY (按列或别名排序)"]
    S7 --> S8["8. LIMIT / OFFSET (截取分页)"]
```

**记牢这张图，你就能秒懂两个困扰新手一年的经典报错：**
1. **为什么 `WHERE` 里不能用 `SELECT` 定义的别名，而 `ORDER BY` 里可以用？**
   ```sql
   -- ❌ 报错！执行第 2 步 WHERE 时，第 5 步的 SELECT 还没执行，数据库还不认识 revenue 这个别名！
   SELECT total_amount * 0.9 AS revenue FROM orders WHERE revenue > 1000;

   -- ✅ 正确：WHERE 里写原表达式；而第 7 步 ORDER BY 在 SELECT 之后执行，可以直接用别名 revenue！
   SELECT total_amount * 0.9 AS revenue FROM orders WHERE total_amount * 0.9 > 1000 ORDER BY revenue DESC;
   ```
2. **为什么 `WHERE` 里绝不能写 `SUM()`、`COUNT()` 等聚合函数？**
   因为第 2 步 `WHERE` 是在第 3 步 `GROUP BY` **之前**逐行过滤的，此时还没分组，根本算不出总和；对聚合结果过滤必须写在 `GROUP BY` 之后的 **`HAVING`** 里！

---

## 2. DDL：表结构设计与字段类型选型规范（MySQL vs SQLite）

### 2.1 字段数据类型怎么选？（避坑清单）

| 业务场景 | MySQL 生产推荐类型 | SQLite 对应类型 | 前端转全栈必知避坑点 |
| --- | --- | --- | --- |
| **自增主键 ID** | `BIGINT UNSIGNED AUTO_INCREMENT` | `INTEGER PRIMARY KEY` | 用户量/消息量大的表一律用 `BIGINT`，防止 `INT`（21亿）溢出 |
| **状态码 / 小整数** | `TINYINT` / `INT` | `INTEGER` | 如评分 `1 / 0 / -1`、软删除标记 `0 / 1` |
| **金额 / 单价 / 税率** | **`DECIMAL(12, 2)`** | `REAL` / `NUMERIC` | **生产铁律：金额严禁用 `FLOAT/DOUBLE`！** 浮点数会有 `0.1 + 0.2 = 0.30000000000000004` 精度丢失，`DECIMAL(12,2)` 表示总共最多12位、小数点后精确2位 |
| **短字符串（姓名/单号/城市）** | `VARCHAR(64)` / `VARCHAR(255)` | `TEXT` | MySQL 建索引的列必须有长度限制（用 `VARCHAR`），不能直接给无长度的 `TEXT` 建普通全列索引 |
| **长文本（Markdown/Prompt/知识切片）** | `TEXT` / `LONGTEXT` | `TEXT` | AI 聊天正文 `content`、RAG 切片原文统一用 `TEXT` 或 `LONGTEXT` |
| **结构化扩展对象** | `JSON` | `TEXT`（存 JSON 字符串） | 存 AI 的 `tool_calls`、`citations`、前端图表快照 `ui_payload` 极度方便 |
| **日期与时间** | `DATETIME` / `DATE` | `TEXT`（存 `'YYYY-MM-DD HH:MM:SS'`） | MySQL 推荐用 `DATETIME`（范围广，不受 `TIMESTAMP` 2038 年上限限制） |

### 2.2 标准生产级建表语句（`CREATE TABLE`）模板

```sql
-- MySQL 8.x 生产级建表示例（以 AI 对话会话表与电商订单表为例）
CREATE TABLE IF NOT EXISTS orders (
    id              BIGINT UNSIGNED PRIMARY KEY AUTO_INCREMENT COMMENT '主键ID',
    order_no        VARCHAR(32)     NOT NULL                   COMMENT '业务唯一订单号',
    customer_id     BIGINT UNSIGNED NOT NULL                   COMMENT '关联客户ID',
    order_date      DATE            NOT NULL                   COMMENT '下单日期 YYYY-MM-DD',
    order_month     CHAR(7)         NOT NULL                   COMMENT '冗余下单月份 YYYY-MM，加速按月统计',
    channel         VARCHAR(32)     NOT NULL DEFAULT '官网商城'  COMMENT '下单渠道',
    status          VARCHAR(20)     NOT NULL DEFAULT 'completed' COMMENT '状态: completed / refunded',
    total_amount    DECIMAL(12, 2)  NOT NULL DEFAULT 0.00      COMMENT '订单实付总金额(元)',
    ext_json        JSON            NULL                       COMMENT '扩展元数据',
    is_deleted      TINYINT(1)      NOT NULL DEFAULT 0         COMMENT '软删除标记: 0正常 1已删',
    created_at      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP COMMENT '创建时间',
    updated_at      DATETIME        NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP COMMENT '更新时间',

    -- 唯一约束：防止同一订单号重复插入
    UNIQUE KEY uk_order_no (order_no),
    -- 普通联合索引：高频按“客户 + 下单日期”或“月份 + 状态”查报表
    KEY idx_customer_date (customer_id, order_date),
    KEY idx_month_status (order_month, status)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='电商订单主表';
```
> **小贴士**：MySQL 字符集永远选 **`utf8mb4`**（真正的 4 字节 UTF-8），千万别选历史遗留的 `utf8`（最多只支持 3 字节，存 Emoji 表情 `📊🚀` 会直接报错崩溃）！

### 2.3 修改表结构（`ALTER TABLE`）与删表

```sql
-- 1. 新增一列（例如给消息表增加用户点踩评价列）
ALTER TABLE ai_chat_messages ADD COLUMN feedback_rating TINYINT NOT NULL DEFAULT 0 COMMENT '1点赞 -1点踩';

-- 2. 修改列类型或默认值（MySQL 语法）
ALTER TABLE orders MODIFY COLUMN channel VARCHAR(64) NOT NULL DEFAULT '企业直采';

-- 3. 给已有大表补充索引
CREATE INDEX idx_orders_city ON customers (city);

-- 4. 删除整张表（高危！生产环境严禁执行）
DROP TABLE IF EXISTS temp_import_orders;
```

---

## 3. DML：数据增删改（INSERT / UPDATE / DELETE）与防删库保命守则

### 3.1 新增数据（`INSERT` 与幂等 `Upsert`）

```sql
-- 1. 标准单条插入（显式指定列名，表加新字段后也不易报错）
INSERT INTO customers (name, city, tier, signup_date)
VALUES ('客户_081', '上海', 'VIP', '2026-12-01');

-- 2. 高性能批量插入（1 次网络往返插入多行，比在 for 循环里发 100 次单条 INSERT 快几十倍）
INSERT INTO products (id, name, category, unit_price, unit_cost)
VALUES
    (9,  'DeepSeek 私有化一体机', 'AI硬件',     89000.00, 52000.00),
    (10, 'MCP 企业连接器企业版',  '企业云订阅', 9800.00,  1200.00);

-- 3. 幂等插入或更新（Upsert）：不存在则插入，唯一键冲突则自动更新
-- 【MySQL 语法】：
INSERT INTO warehouse_inventory (id, city, sku_name, stock_qty)
VALUES (2, '深圳', 'DeepEdge AI 推理服务器 X1', 80)
ON DUPLICATE KEY UPDATE stock_qty = stock_qty + VALUES(stock_qty);

-- 【SQLite / PostgreSQL 语法】：
INSERT INTO sop_documents (doc_id, title, category, content, updated_at)
VALUES ('DOC-01', '新版极端天气赔付规范', '供应链', '正文...', '2026-12-17')
ON CONFLICT(doc_id) DO UPDATE SET
    title = excluded.title,
    content = excluded.content,
    updated_at = excluded.updated_at;
```

### 3.2 更新数据（`UPDATE`）

```sql
-- 将订单 105 的状态改为已退款，并同时更新多个字段
UPDATE orders
SET status = 'refunded',
    channel = '售后人工处理'
WHERE id = 105;

-- 基于原值做原子递增/扣减（并发安全基础：直接在数据库内计算，不要先读到 JS/Python 算完再写回）
UPDATE warehouse_inventory
SET stock_qty = stock_qty + 80
WHERE city = '深圳' AND id = 2;
```

### 3.3 删除数据（`DELETE` vs 软删除）

```sql
-- 物理删除（真把这行从磁盘抹掉，难以恢复）
DELETE FROM support_tickets WHERE ticket_id = 'TK-1208-101';

-- ✅ 企业生产真实做法：软删除（Soft Delete）—— 其实是一条 UPDATE！
UPDATE ai_chat_sessions
SET is_deleted = 1
WHERE session_uid = 'sess_8f92a1';
-- 之后所有业务查询统一带上 WHERE is_deleted = 0
```

> 🛡️ **【后端工程师防删库跑路保命铁律】**
> 一旦 `UPDATE` 或 `DELETE` **忘写 `WHERE` 条件**，整张表几百万条数据会在 0.1 秒内全部被改掉或清空！
> **养成肌肉记忆**：每次手写 `UPDATE / DELETE` 时，先把开头写成 `SELECT COUNT(*) FROM 表 WHERE ...`，确认查出来的行数确实是你预期的那 1 条或几条，再把 `SELECT COUNT(*)` 替换成 `UPDATE / DELETE`！

---

## 4. DQL 单表查询全语法精讲（WHERE / NULL 陷阱 / CASE WHEN / 分页）

以下所有 SQL 均基于 `01_nl2sql_bi_copilot` 的 4 张表：
- `customers(id, name, city, tier, signup_date)`
- `products(id, name, category, unit_price, unit_cost)`
- `orders(id, customer_id, order_date, order_month, channel, status, total_amount)`
- `order_items(id, order_id, product_id, quantity, unit_price, subtotal, profit)`

### 4.1 列选择、计算列、别名（`AS`）与去重（`DISTINCT`）

```sql
-- 查询商品名、单价、单件毛利与毛利率（保留2位小数）
SELECT
    id,
    name AS product_name,
    category,
    unit_price,
    ROUND(unit_price - unit_cost, 2) AS unit_profit,
    ROUND((unit_price - unit_cost) * 100.0 / unit_price, 1) AS margin_pct
FROM products;

-- 查看客户覆盖了哪些不重复的城市（类似 JS 的 [...new Set(customers.map(c => c.city))]）
SELECT DISTINCT city FROM customers;

-- 多列组合去重：查看所有出现过的 (城市, 会员等级) 组合
SELECT DISTINCT city, tier FROM customers;
```
> **注意字符串引号规范**：在标准 SQL（SQLite / PostgreSQL / 严格模式 MySQL）中，**字符串值一律用单引号 `'上海'`**，不要像 JS 一样习惯性用双引号 `"上海"`（双引号在标准 SQL 里代表“列名或表名标识符”）！

### 4.2 `WHERE` 条件过滤大全

```sql
-- 1. 比较与逻辑组合 (AND 优先级高于 OR，混用时务必加圆括号！)
SELECT *
FROM orders
WHERE status = 'completed'
  AND total_amount >= 10000
  AND (channel = '企业直采' OR channel = '官网商城');

-- 2. 范围查询 BETWEEN ... AND ... （注意：两端都是包含在内的闭区间 [A, B]！）
SELECT *
FROM orders
WHERE order_date BETWEEN '2026-10-01' AND '2026-10-31';
-- 完全等价于：order_date >= '2026-10-01' AND order_date <= '2026-10-31'

-- 3. 集合枚举 IN / NOT IN （类似 JS 的 ['上海', '北京', '深圳'].includes(c.city)）
SELECT * FROM customers WHERE city IN ('上海', '北京', '深圳');

-- 4. 模糊匹配 LIKE（% 代表任意 0~N 个字符，_ 代表恰好 1 个字符）
SELECT * FROM products WHERE name LIKE 'DeepEdge%';   -- 以 DeepEdge 开头（✅ 能走索引）
SELECT * FROM products WHERE name LIKE '%AI%';        -- 包含 AI（⚠️ 前置 % 无法走普通 B+ 树索引）
SELECT * FROM customers WHERE name LIKE '客户_00_';   -- 匹配 客户_001 ~ 客户_009
```

---

### 4.3 【前端头号大坑】SQL 中 `NULL` 的三大诡异行为

在 JS 里 `null === null` 是 `true`，但在 SQL 里 **`NULL` 代表“未知（Unknown）”**，任何值和“未知”做普通比较（`=`、`!=`、`<>`），结果既不是 `true` 也不是 `false`，而是 `UNKNOWN`（直接被 `WHERE` 丢弃）！

```sql
-- ❌ 错误 1：永远查不出任何记录（哪怕表里有 1000 条 decided_at 是 NULL）！
SELECT * FROM hitl_approvals WHERE decided_at = NULL;
SELECT * FROM hitl_approvals WHERE decided_at != NULL;

-- ✅ 正确写法：必须用 IS NULL / IS NOT NULL
SELECT * FROM hitl_approvals WHERE decided_at IS NULL;
SELECT * FROM hitl_approvals WHERE decided_at IS NOT NULL;

-- ❌ 错误 2：NOT IN 列表里只要混入一个 NULL，结果永远是 0 行！
-- 原因：x NOT IN (1, 2, NULL) 等价于 x != 1 AND x != 2 AND x != NULL（最后一项为 UNKNOWN，整体全假）
SELECT * FROM orders WHERE customer_id NOT IN (1, 2, NULL); -- 永远返回空！

-- ❌ 错误 3：任何数字和 NULL 做加减乘除，结果全变成 NULL！
-- ✅ 正确写法：用 COALESCE(字段, 默认值) 兜底（相当于 JS 的 val ?? 0）
SELECT COALESCE(SUM(total_amount), 0) AS safe_total FROM orders WHERE order_month = '2099-01';
```

---

### 4.4 条件分支表达式 `CASE WHEN`（SQL 里的 `if / else if` 或三元运算符）

```sql
-- 按订单金额自动打上订单规模标签
SELECT
    id,
    total_amount,
    CASE
        WHEN total_amount >= 20000 THEN '大额企业单'
        WHEN total_amount >= 5000  THEN '中型标准单'
        ELSE '小额零售单'
    END AS order_size_tag
FROM orders
WHERE status = 'completed';
```

### 4.5 排序（`ORDER BY`）与分页查询（`LIMIT / OFFSET`）

```sql
-- 先按城市升序(ASC 默认可省)，同一城市内按注册日期降序(DESC 最新在前)
SELECT id, name, city, signup_date
FROM customers
ORDER BY city ASC, signup_date DESC;

-- 标准前端分页列表：假设前端传 page = 3, pageSize = 10
-- 偏移量 offset = (page - 1) * pageSize = 20
SELECT id, customer_id, order_date, total_amount
FROM orders
ORDER BY id DESC
LIMIT 10 OFFSET 20;
-- 注：MySQL 也支持简写 LIMIT 20, 10（注意简写是 偏移量在前、条数在后，容易写反，推荐统一写 LIMIT 10 OFFSET 20！）
```

---

## 5. 聚合函数与分组统计（`GROUP BY` + `HAVING` 报表核心）

### 5.1 五大基础聚合函数

| 函数 | 作用 | 关键细节 |
| --- | --- | --- |
| `COUNT(*)` | 统计总行数（含 `NULL` 行） | **统计表行数一律用 `COUNT(*)`**，数据库做过专门优化 |
| `COUNT(列名)` | 统计该列**非 `NULL`** 的行数 | `COUNT(decided_at)` 只算已审批完的单数 |
| `COUNT(DISTINCT 列名)` | 去重后计数 | `COUNT(DISTINCT customer_id)` 统计**下单独立客户数（UV）** |
| `SUM(列名)` | 求和 | 空集时返回 `NULL`，常配合 `ROUND(SUM(...), 2)` |
| `AVG(列名)` | 求平均值 | 自动忽略 `NULL` 行（分母不含 `NULL` 行） |
| `MAX(列名)` / `MIN(列名)` | 最大值 / 最小值 | 不仅支持数字，也支持日期字符串（如最近一次下单日期 `MAX(order_date)`） |

### 5.2 `GROUP BY` 分组与 `HAVING` 组过滤

```sql
-- 需求：统计每个渠道已完成订单的笔数、成交总额(GMV)、客单价(AOV)，只保留成交总额超过 150,000 元的主力渠道
SELECT
    channel,
    COUNT(*)                        AS order_count,
    COUNT(DISTINCT customer_id)     AS unique_buyers,
    ROUND(SUM(total_amount), 2)     AS gmv,
    ROUND(AVG(total_amount), 2)     AS avg_order_value
FROM orders
WHERE status = 'completed'          -- 1. 分组前：先剔除退款单
GROUP BY channel                    -- 2. 按渠道分组
HAVING SUM(total_amount) > 150000   -- 3. 分组后：只留总 GMV > 15万 的渠道组
ORDER BY gmv DESC;                  -- 4. 按 GMV 从高到低排
```

> **黄金语法铁律**：一旦写了 `GROUP BY channel`，那么 `SELECT` 后面出现的列，**要么是 `GROUP BY` 里的维度列（`channel`），要么必须包在聚合函数里（`SUM/COUNT/AVG/MAX`）**！绝不能写 `SELECT channel, customer_id, SUM(total_amount) FROM orders GROUP BY channel`（因为一个渠道有几百个不同 `customer_id`，数据库不知道该吐哪一个）。

### 5.3 【高阶报表神技】`COUNT / SUM + CASE WHEN` 条件聚合（透视表一行搞定）

面试与 BI 看板超高频题：**“用一条 SQL 同时查出每个月的总订单数、已完成订单数、退款订单数、退款率、以及实际成交额（不含退款）”**：

```sql
SELECT
    order_month,
    COUNT(*)                                                        AS total_orders,
    SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END)           AS completed_orders,
    SUM(CASE WHEN status = 'refunded'  THEN 1 ELSE 0 END)           AS refunded_orders,
    ROUND(
        SUM(CASE WHEN status = 'refunded' THEN 1 ELSE 0 END) * 100.0 / COUNT(*),
        2
    )                                                               AS refund_rate_pct,
    ROUND(
        SUM(CASE WHEN status = 'completed' THEN total_amount ELSE 0 END),
        2
    )                                                               AS net_gmv
FROM orders
GROUP BY order_month
ORDER BY order_month ASC;
```

---

## 6. 多表关联查询（`JOIN` 全家桶与 `ON` vs `WHERE` 致命陷阱）

关系型数据库为了避免数据冗余（比如客户改了城市，不用去改他历史 100 笔订单），把客户信息存在 `customers` 表，订单只存 `customer_id`。查询时通过 `JOIN` 把多张表横向拼起来。

### 6.1 四种 `JOIN` 的直观对比

```mermaid
flowchart TD
    J1["INNER JOIN (内连接 / 交集): 两边都能匹配上才保留，任一边没对上就丢弃"]
    J2["LEFT JOIN (左外连接 / 最常用): 左表记录 100% 全保留；右表对不上的列全部填 NULL"]
    J3["RIGHT JOIN (右外连接): 右表全保留；工程规范一般统一把主表放左边改写为 LEFT JOIN"]
    J4["SELF JOIN (自连接): 同一张表起两个别名自己连自己 (如查子切片对应的父切片、员工对应的直属上级)"]
```

#### 实战 1：三表 `INNER JOIN`（统计各商品品类的真实销售毛利排行）
因为要排除退款单，而 `status` 在 `orders` 表、`profit` 在 `order_items` 表、`category` 在 `products` 表，需要三表串联：

```sql
SELECT
    p.category                      AS category,
    SUM(oi.quantity)                AS total_units_sold,
    ROUND(SUM(oi.subtotal), 2)      AS total_sales,
    ROUND(SUM(oi.profit), 2)        AS total_profit
FROM order_items AS oi
INNER JOIN orders AS o   ON oi.order_id = o.id
INNER JOIN products AS p ON oi.product_id = p.id
WHERE o.status = 'completed'
GROUP BY p.category
ORDER BY total_profit DESC;
```

#### 实战 2：`LEFT JOIN` 查“注册了但从未下过单的沉睡客户”
如果用 `INNER JOIN`，没下过单的客户会直接消失；必须用 `customers LEFT JOIN orders`，然后找右表主键 `o.id IS NULL` 的行：

```sql
SELECT
    c.id,
    c.name,
    c.city,
    c.tier,
    c.signup_date
FROM customers AS c
LEFT JOIN orders AS o ON c.id = o.customer_id
WHERE o.id IS NULL;
```

---

### 6.2 【面试必考大坑】`LEFT JOIN` 中条件写在 `ON` 后面 vs `WHERE` 后面的天壤之别！

假设需求是：**“列出所有 80 位客户，以及他们在 `2026-11` 月份的成交总额（11 月没买过的客户也要显示出来，金额记为 0）”**。

对比下面两条只有 1 个词位置不同的 SQL：

```sql
-- ❌ 错误写法：把右表过滤条件 o.order_month = '2026-11' 写在了 WHERE 里！
-- 后果：11月没下单的客户，LEFT JOIN 拼完后 o.order_month 是 NULL；
--       接着执行 WHERE NULL = '2026-11' 不成立，这些客户全被删光了！LEFT JOIN 彻底退化成了 INNER JOIN！
SELECT c.id, c.name, COALESCE(SUM(o.total_amount), 0) AS nov_gmv
FROM customers c
LEFT JOIN orders o ON c.id = o.customer_id
WHERE o.order_month = '2026-11' AND o.status = 'completed'
GROUP BY c.id, c.name;

-- ✅ 正确写法：对右表的过滤条件必须写在 ON 子句里（连表匹配时只挑 11 月已完成的订单连，没连上的客户保留并补 NULL）！
SELECT c.id, c.name, ROUND(COALESCE(SUM(o.total_amount), 0), 2) AS nov_gmv
FROM customers c
LEFT JOIN orders o
       ON c.id = o.customer_id
      AND o.order_month = '2026-11'
      AND o.status = 'completed'
GROUP BY c.id, c.name
ORDER BY nov_gmv DESC;
```

### 6.3 纵向合并结果集：`UNION` vs `UNION ALL`
- `UNION ALL`：直接把上下两次 `SELECT` 的行拼在一起（**不去重、不排序，性能极高，95% 场景选它**）。
- `UNION`：拼完后做全量去重（有额外排序去重开销）。
- 要求：上下两个 `SELECT` 的列数和对应列类型必须一致。

---

## 7. 子查询与 `WITH` 公共表表达式（CTE：像写 `const` 变量一样拆解复杂 SQL）

当一个复杂问题一步算不出来时（比如“找出累计消费金额高于全公司客户平均消费额的 VIP 客户”），如果层层套括号写子查询，3 层以上就没人看得懂了。

现代 SQL（MySQL 8.0+ / PostgreSQL / SQLite 3.8.3+）全面支持 **`WITH ... AS (...)`（CTE，Common Table Expression）**——**完全等价于你在 TypeScript 里一步步定义中间变量 `const step1 = ...; const step2 = ...;`**！

```sql
-- 需求：找出“个人累计实际消费额”高于“所有下单客户平均累计消费额”的高价值客户名单
WITH customer_ltv AS (
    -- 第 1 步（相当于 const customer_ltv = ...）：先算出每位客户的累计成交额与订单数
    SELECT
        customer_id,
        COUNT(*)                    AS order_cnt,
        ROUND(SUM(total_amount), 2) AS total_spent
    FROM orders
    WHERE status = 'completed'
    GROUP BY customer_id
),
avg_benchmark AS (
    -- 第 2 步（相当于 const avg_benchmark = ...）：基于第 1 步结果算出全网人均消费基准线
    SELECT ROUND(AVG(total_spent), 2) AS avg_spent
    FROM customer_ltv
)
-- 第 3 步：主查询关联客户表输出最终名单，清晰直观！
SELECT
    c.id,
    c.name,
    c.city,
    c.tier,
    ltv.order_cnt,
    ltv.total_spent,
    bm.avg_spent AS company_avg
FROM customer_ltv AS ltv
INNER JOIN customers AS c ON ltv.customer_id = c.id
CROSS JOIN avg_benchmark AS bm
WHERE ltv.total_spent > bm.avg_spent
ORDER BY ltv.total_spent DESC;
```
> 💡 **在本项目 Text-to-SQL 安全护栏中的呼应**：还记得 `01_nl2sql_bi_copilot/backend/app.py` 里的 `if first_word not in ("SELECT", "WITH"):` 吗？只读护栏之所以专门放行 `WITH` 开头，就是因为大模型写多步复杂 BI 分析 SQL 时非常依赖 CTE！

---

## 8. 窗口函数（Window Functions：大厂面试与高阶 BI 分析分水岭）

### 8.1 一句话搞懂窗口函数和 `GROUP BY` 的区别
- **`GROUP BY`**：把上海的 50 个客户**压扁折叠成 1 行**（明细行没了）。
- **窗口函数 `OVER (...)`**：**不折叠任何一行明细**，而是像给每一行开了一个“透视窗”，算出它在所属分组里的**排名、本组总和、上一行的值**，直接作为新的一列贴在原行旁边！

**通用语法模板：**
```sql
窗口函数() OVER (
    PARTITION BY 按哪个维度分组   -- 可选；不写则把整张表当成一个大窗口
    ORDER BY     组内按什么排序   -- 排名和累计计算必填
)
```

---

### 8.2 高频场景一：分组 Top-N 排名（每座城市消费最高的前 3 名客户）

先区分三个必考排名函数（假设组内金额为 `100, 100, 90`）：
- `ROW_NUMBER()`：`1, 2, 3`（绝不并列，严格递增——**取分组 Top-N 最常用**）
- `RANK()`：`1, 1, 3`（并列占名次，下一名跳号，像奥运会奖牌榜）
- `DENSE_RANK()`：`1, 1, 2`（并列不跳号）

```sql
-- 经典面试真题：查出【每个城市】累计成交额排名前 3 的客户
WITH city_customer_sales AS (
    SELECT
        c.city,
        c.name,
        c.tier,
        ROUND(SUM(o.total_amount), 2) AS total_spent
    FROM orders o
    INNER JOIN customers c ON o.customer_id = c.id
    WHERE o.status = 'completed'
    GROUP BY c.id, c.city, c.name, c.tier
),
ranked AS (
    SELECT
        city,
        name,
        tier,
        total_spent,
        -- 在每个 city 内部按 total_spent 从高到低打上 1, 2, 3... 行号
        ROW_NUMBER() OVER (PARTITION BY city ORDER BY total_spent DESC) AS rk
    FROM city_customer_sales
)
SELECT city, rk, name, tier, total_spent
FROM ranked
WHERE rk <= 3
ORDER BY city, rk;
```

### 8.3 高频场景二：用 `LAG()` 计算月度营收环比增长率（MoM%）

以前算“本月相比上月增长了百分之几”要写极其痛苦的自连接，用窗口函数 `LAG(列名, 往前取几行)` 只需 1 行：

```sql
WITH monthly_gmv AS (
    SELECT
        order_month,
        ROUND(SUM(total_amount), 2) AS gmv
    FROM orders
    WHERE status = 'completed'
    GROUP BY order_month
)
SELECT
    order_month,
    gmv,
    -- 取按月份排序的上一行 gmv（6月没有上月，返回 NULL）
    LAG(gmv, 1) OVER (ORDER BY order_month) AS prev_month_gmv,
    -- 计算月度环比增长率 (%)
    ROUND(
        (gmv - LAG(gmv, 1) OVER (ORDER BY order_month)) * 100.0
        / LAG(gmv, 1) OVER (ORDER BY order_month),
        2
    ) AS mom_growth_pct
FROM monthly_gmv
ORDER BY order_month;
```

### 8.4 高频场景三：累计求和与全网占比（无需子查询）

```sql
WITH city_gmv AS (
    SELECT c.city, ROUND(SUM(o.total_amount), 2) AS revenue
    FROM orders o
    JOIN customers c ON o.customer_id = c.id
    WHERE o.status = 'completed'
    GROUP BY c.city
)
SELECT
    city,
    revenue,
    -- SUM() OVER () 括号留空代表全表总和，直接算出当前城市占全国总营收的百分比！
    ROUND(revenue * 100.0 / SUM(revenue) OVER (), 2) AS share_pct,
    -- 按营收从高到低算累计营收（帕累托二八累计曲线）
    ROUND(SUM(revenue) OVER (ORDER BY revenue DESC), 2) AS cumulative_revenue
FROM city_gmv
ORDER BY revenue DESC;
```

---

## 9. 高频内置函数速查手册（字符串 / 日期 / 数值 / JSON 方言对照）

做 Text-to-SQL 或全栈开发时，最容易踩的坑就是 **MySQL 和 SQLite 的函数名差异**：

| 功能 | MySQL 8.x 写法 | SQLite 写法 | 说明与示例 |
| --- | --- | --- | --- |
| **字符串拼接** | `CONCAT(city, '-', name)` | `city \|\| '-' \|\| name` | 注意 MySQL 默认 `\|\|` 是逻辑或，拼接必须用 `CONCAT` |
| **截取子串** | `SUBSTRING(str, 1, 8)` | `SUBSTR(str, 1, 8)` | **注意：SQL 下标从 `1` 开始，不是 JS 的 `0`！** |
| **字符长度** | `CHAR_LENGTH(str)` | `LENGTH(str)` | MySQL 的 `LENGTH('上海')` 返回字节数 `6`，算字数要用 `CHAR_LENGTH` |
| **空值兜底** | `COALESCE(col, 0)` / `IFNULL(col, 0)` | `COALESCE(col, 0)` / `IFNULL(col, 0)` | **`COALESCE` 所有数据库通用**，优先使用！ |
| **四舍五入** | `ROUND(val, 2)` | `ROUND(val, 2)` | 两端完全一致 |
| **当前日期时间** | `NOW()` / `CURDATE()` | `datetime('now', 'localtime')` / `date('now')` | SQLite 默认 `now` 是 UTC 时间，加 `'localtime'` 转本地时区 |
| **日期格式化提取年月** | `DATE_FORMAT(order_date, '%Y-%m')` | `strftime('%Y-%m', order_date)` | 提取 `'2026-11'` |
| **查询近 7 天数据** | `order_date >= DATE_SUB(CURDATE(), INTERVAL 7 DAY)` | `order_date >= date('now', '-7 days')` | 报表时间窗口过滤高频写法 |
| **两个日期相差天数** | `DATEDIFF('2026-12-10', '2026-12-01')` | `julianday('2026-12-10') - julianday('2026-12-01')` | 返回 `9` |
| **提取 JSON 字段** | `ui_payload->>'$.chart.type'` | `json_extract(ui_payload, '$.chart.type')` | 在 MySQL `ai_chat_messages` 表按图表类型筛选历史记录极其实用 |

---

## 10. 事务（ACID）、行锁与高并发库存防超卖实战

### 10.1 什么是事务（Transaction）？
以你项目 `enterprise-ai-project` 中的 **HITL 跨仓紧急调拨审批** 为例：上海总仓减 80 台，深圳仓加 80 台，审批单改状态为 `APPROVED`。这三步必须**“同生共死”**——如果上海仓扣完了，深圳仓加库存时断电报错，绝不能白白丢掉 80 台服务器！

```sql
START TRANSACTION;  -- 开启事务（SQLite 为 BEGIN TRANSACTION;）

UPDATE biz_warehouse_inventory SET stock_qty = stock_qty - 80 WHERE id = 1 AND stock_qty >= 80;
UPDATE biz_warehouse_inventory SET stock_qty = stock_qty + 80 WHERE id = 2;
UPDATE ai_hitl_approvals SET status = 'APPROVED', decided_at = NOW() WHERE approval_uid = 'AP-1001';

COMMIT;             -- 全部成功，正式持久化落盘！
-- 若中间任何一步报错，执行 ROLLBACK; 瞬间退回事务开始前的状态。
```

**ACID 四大特性大白话记忆：**
- **A（Atomicity 原子性）**：要么全成功，要么全回滚，没有中间态。
- **C（Consistency 一致性）**：调拨前后两仓总库存之和守恒，不违反业务约束。
- **I（Isolation 隔离性）**：多个并发请求同时跑事务时互不干扰（常见隔离级别：`READ COMMITTED` 读已提交、MySQL 默认 `REPEATABLE READ` 可重复读）。
- **D（Durability 持久性）**：一旦 `COMMIT` 成功，哪怕下一秒服务器断电，重启后数据依然在（靠 Redo Log 保证）。

---

### 10.2 高并发秒杀 / 扣库存怎么防止“超卖”？（对应 `03_multi_agent_pr_guardian` 靶场 1）

**❌ 致命错误写法（先 `SELECT` 到内存，判断够用再 `UPDATE`）**：
```python
# 两个并发请求在 1ms 内同时执行 SELECT，都读到 stock = 2：
stock = cur.execute("SELECT stock FROM products WHERE id = 1").fetchone()[0]
if stock >= 2:
    # 两个人各自算出 2 - 2 = 0，或者扣了两次却没拦截住，直接把 2 台库存卖给了 2 个人（超卖 4 台）！
    cur.execute("UPDATE products SET stock = ? WHERE id = 1", (stock - 2,))
```

**✅ 生产级正确写法 1：CAS 原子条件更新（最轻量、高并发首选）**
把 `stock >= 购买量` 直接放进 `UPDATE` 的 `WHERE` 条件里，利用数据库单条 `UPDATE` 自带的行级排他锁原子完成校验与扣减：
```sql
UPDATE products
SET stock = stock - 2
WHERE id = 1 AND stock >= 2;
```
然后检查数据库返回的受影响行数 `cursor.rowcount`：`rowcount == 1` 说明抢购扣减成功；`rowcount == 0` 说明库存不足，直接回滚提示售罄！

**✅ 生产级正确写法 2：事务内悲观锁 `SELECT ... FOR UPDATE`（MySQL InnoDB）**
当扣库存前需要做多表复杂核算时，在事务里用 `FOR UPDATE` 锁住这一行，其他并发事务执行到这行会自动排队等待，直到当前事务 `COMMIT`：
```sql
START TRANSACTION;
SELECT id, price, stock FROM products WHERE id = 1 FOR UPDATE;
-- 此时其他并发线程无法修改 id=1 的库存，安全校验并更新后提交：
UPDATE products SET stock = stock - 2 WHERE id = 1;
COMMIT;
```

---

## 11. B+ 树索引原理、7 大索引失效场景与 `EXPLAIN` 慢查询调优

### 11.1 索引与“最左前缀原则”
没有索引的表就像一本没有目录的 1000 页词典，查 `WHERE city = '深圳'` 只能从第 1 行翻到第 100 万行（**全表扫描 `ALL`**）。
建立联合索引 `KEY idx_city_tier_date (city, tier, signup_date)`，就像词典先按 **`city` 排序**，同城市内按 **`tier` 排序**，同等级内再按 **`signup_date` 排序**。

由此诞生面试必考的**最左前缀匹配原则（过桥法则：桥头断了后面全过不去）**：
- `WHERE city = '上海'` → ✅ 走索引
- `WHERE city = '上海' AND tier = 'VIP'` → ✅ 走索引
- `WHERE tier = 'VIP'` → ❌ **不走该联合索引！**（跳过了最左边的 `city`，目录没法定位）
- `WHERE city = '上海' AND signup_date > '2026-03-01'` → ⚠️ 只有 `city` 走了索引，中间跳过了 `tier`，后面的 `signup_date` 无法利用索引有序性。

### 11.2 7 大常见“写了索引却失效”的坑及改写方案

| 序号 | 索引失效错误写法 | 为什么失效 / 正确改写方案 |
| --- | --- | --- |
| 1 | `WHERE YEAR(order_date) = 2026` | **对索引列套了函数或运算** → 改为范围：`WHERE order_date >= '2026-01-01' AND order_date < '2027-01-01'` |
| 2 | `WHERE total_amount + 100 > 5000` | **索引列参与算术计算** → 把计算移到等号右边：`WHERE total_amount > 4900` |
| 3 | `WHERE phone = 13800138000` | **隐式类型转换**（`phone` 是 `VARCHAR` 字符串却传了数字，底层对每行转浮点数导致全表扫） → **必须加单引号** `'13800138000'`！ |
| 4 | `WHERE name LIKE '%推理盒子%'` | **左模糊 `%` 开头** → 若只需前缀匹配改 `'DeepEdge%'`；若必须全文模糊搜索，上全文索引或 ES / RAG |
| 5 | `WHERE city = '上海' OR channel = '直采'` | `OR` 两边只要有一个列（如 `channel`）没建索引，整个查询全部退化为全表扫描 |
| 6 | `WHERE status != 'completed'` | 负向查询（`!=`、`<>`、`NOT IN`）在高占比数据下优化器常放弃索引直接扫全表 |
| 7 | `SELECT * FROM BigTable ...` | 无脑 `SELECT *` 查出不需要的大 `TEXT/JSON` 列导致大量回表 I/O → 按需只查需要的列 |

### 11.3 10 秒看懂 `EXPLAIN` 慢查询体检报告

当发现某个接口慢（> 500ms）时，在 SQL 最前面加上 `EXPLAIN ` 运行：
```sql
EXPLAIN SELECT customer_id, SUM(total_amount) FROM orders WHERE order_month = '2026-11' GROUP BY customer_id;
```
重点只盯 4 列：
1. **`type`（访问类型，从快到慢）**：`const`（主键/唯一键定死1行） > `ref`（普通索引等值匹配） > `range`（索引范围扫描） > `index`（扫整个索引树） > **`ALL`（危险红灯：全表扫描，赶紧加索引或改 SQL！）**。
2. **`key`**：实际命中的索引名（如果是 `NULL` 说明没走索引）。
3. **`rows`**：优化器预估需要扫描的行数（越小越好）。
4. **`Extra`**：看到 `Using index`（覆盖索引，极快）是好事；看到 `Using filesort`（文件外部排序）或 `Using temporary`（建临时表分组）且数据量大时，说明 `ORDER BY / GROUP BY` 没借上索引顺序。

---

## 12. AI 应用开发专属 SQL 规范 & 本地数据库 6 道实战练习题（附答案）

### 12.1 永远用“参数化占位符”根治 SQL 注入

前端同学转写后端 SQL 时，**千万不要习惯性地用 JS 模板字符串 `` `...${userInput}` `` 或 Python `f"...{userInput}"` 拼接 SQL！**
一旦用户输入 `username = "' OR '1'='1"`，拼接出来的 SQL 变成：
`SELECT * FROM users WHERE username = '' OR '1'='1'`（条件恒成立，直接绕过登录或拉出全表数据！）。

```python
# ❌ 高危漏洞写法（字符串拼接）
cur.execute(f"SELECT * FROM customers WHERE city = '{city}'")

# ✅ 100% 免疫 SQL 注入写法（参数化预编译绑定）
# SQLite 用 ? 占位（注意单元素元组末尾必须有逗号）：
cur.execute("SELECT * FROM customers WHERE city = ?", (city,))

# MySQL (PyMySQL) 用 %s 占位；SQLAlchemy text() 用 :city 命名参数：
conn.execute(text("SELECT * FROM customers WHERE city = :city"), {"city": city})
```
> **原理**：参数化查询会先把带 `?` 的 SQL 语法树发给数据库编译定型，随后传进去的 `city` 参数只会当作纯字符串字面量处理，里面的单引号和 `OR` 永远不可能改变 SQL 语法结构。

---

### 12.2 零安装立刻练手：在你的本地 `ecommerce_bi.db` 上跑通 6 道进阶实战题

你可以直接用编辑器里的 **SQLite Viewer / SQLite** 插件打开 `enterprise_ai_demos/01_nl2sql_bi_copilot/backend/ecommerce_bi.db`，或者在 PowerShell 中运行以下命令测试你的 SQL：

```powershell
python -c "import sqlite3; c=sqlite3.connect(r'f:\project\AI应用开发\AI appointment develop\enterprise_ai_demos\01_nl2sql_bi_copilot\backend\ecommerce_bi.db'); print(c.execute('''在这里粘贴下面的任意一条SQL''').fetchall())"
```

#### 练习 1（基础过滤 + 排序分页）：查出单价在 1000 到 15000 元之间、不属于“智能办公”品类的商品，按毛利从高到低排
```sql
SELECT
    id,
    name,
    category,
    unit_price,
    ROUND(unit_price - unit_cost, 2) AS unit_profit
FROM products
WHERE unit_price BETWEEN 1000 AND 15000
  AND category != '智能办公'
ORDER BY unit_profit DESC;
```

#### 练习 2（多表 JOIN + GROUP BY 聚合）：统计各城市 VIP 会员的累计实际成交额（排除退款）与订单笔数排行
```sql
SELECT
    c.city,
    COUNT(o.id)                     AS vip_orders,
    ROUND(SUM(o.total_amount), 2)   AS vip_revenue
FROM orders AS o
INNER JOIN customers AS c ON o.customer_id = c.id
WHERE o.status = 'completed'
  AND c.tier = 'VIP'
GROUP BY c.city
ORDER BY vip_revenue DESC;
```

#### 练习 3（LEFT JOIN 防漏统计）：查出所有 8 款商品的累计销量与累计利润（即使某款商品一件没卖出去也要显示 0）
```sql
SELECT
    p.id,
    p.name,
    p.category,
    COALESCE(SUM(oi.quantity), 0)           AS sold_qty,
    ROUND(COALESCE(SUM(oi.profit), 0), 2)   AS total_profit
FROM products AS p
LEFT JOIN order_items AS oi ON p.id = oi.product_id
LEFT JOIN orders AS o       ON oi.order_id = o.id AND o.status = 'completed'
GROUP BY p.id, p.name, p.category
ORDER BY total_profit DESC;
```

#### 练习 4（条件聚合 `CASE WHEN`）：统计各销售渠道的总单量、退款单量与退款率（按退款率从高到低排）
```sql
SELECT
    channel,
    COUNT(*)                                                AS total_cnt,
    SUM(CASE WHEN status = 'refunded' THEN 1 ELSE 0 END)    AS refund_cnt,
    ROUND(
        SUM(CASE WHEN status = 'refunded' THEN 1 ELSE 0 END) * 100.0 / COUNT(*),
        2
    )                                                       AS refund_rate_pct
FROM orders
GROUP BY channel
ORDER BY refund_rate_pct DESC;
```

#### 练习 5（CTE + 复购分析）：计算平台的“复购客户占比”（下过 2 单及以上已完成订单的客户数 / 下过单的总客户数）
```sql
WITH buyer_freq AS (
    SELECT
        customer_id,
        COUNT(*) AS completed_cnt
    FROM orders
    WHERE status = 'completed'
    GROUP BY customer_id
)
SELECT
    COUNT(*)                                                        AS active_buyers,
    SUM(CASE WHEN completed_cnt >= 2 THEN 1 ELSE 0 END)             AS repeat_buyers,
    ROUND(
        SUM(CASE WHEN completed_cnt >= 2 THEN 1 ELSE 0 END) * 100.0 / COUNT(*),
        2
    )                                                               AS repeat_rate_pct
FROM buyer_freq;
```

#### 练习 6（窗口函数终极大招）：找出每个商品品类（`category`）旗下总利润排名第 1 的“品类利润王”单品
```sql
WITH sku_profit AS (
    SELECT
        p.category,
        p.name AS product_name,
        SUM(oi.quantity)           AS sold_qty,
        ROUND(SUM(oi.profit), 2)   AS net_profit
    FROM order_items AS oi
    INNER JOIN orders AS o   ON oi.order_id = o.id
    INNER JOIN products AS p ON oi.product_id = p.id
    WHERE o.status = 'completed'
    GROUP BY p.id, p.category, p.name
),
ranked_sku AS (
    SELECT
        category,
        product_name,
        sold_qty,
        net_profit,
        ROW_NUMBER() OVER (PARTITION BY category ORDER BY net_profit DESC) AS rk
    FROM sku_profit
)
SELECT category, product_name, sold_qty, net_profit
FROM ranked_sku
WHERE rk = 1
ORDER BY net_profit DESC;
```

