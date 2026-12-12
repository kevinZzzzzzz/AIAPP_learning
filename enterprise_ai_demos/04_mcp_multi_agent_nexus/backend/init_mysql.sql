-- =====================================================================
-- NexusFlow (04_mcp_multi_agent_nexus) MySQL 初始化建库建表脚本
-- 说明：
-- 1. 启动 `python3 backend/app.py` 时会自动执行同等建库建表与 402 条订单等种子数据灌入；
-- 2. 你也可以直接在 DBeaver 中打开本脚本执行建库与结构预览。
-- =====================================================================

CREATE DATABASE IF NOT EXISTS `nexus_enterprise`
  DEFAULT CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE `nexus_enterprise`;

-- 1. ERP 区域经营订单表
CREATE TABLE IF NOT EXISTS `regional_orders` (
    `id` INT PRIMARY KEY COMMENT '订单主键ID',
    `order_month` VARCHAR(16) NOT NULL COMMENT '订单月份 YYYY-MM',
    `city` VARCHAR(32) NOT NULL COMMENT '所属城市',
    `category` VARCHAR(64) NOT NULL COMMENT '产品大类',
    `customer_tier` VARCHAR(32) NOT NULL COMMENT '客户等级 VIP/Enterprise/Standard',
    `status` VARCHAR(32) NOT NULL COMMENT '履约状态 completed/delayed/refunded',
    `revenue` DECIMAL(12, 2) NOT NULL COMMENT '订单营收(元)',
    `profit` DECIMAL(12, 2) NOT NULL COMMENT '订单毛利(元)',
    INDEX `idx_orders_city_status` (`city`, `status`),
    INDEX `idx_orders_month` (`order_month`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='ERP区域经营订单表';

-- 2. 区域核心仓储实时库存表
CREATE TABLE IF NOT EXISTS `warehouse_inventory` (
    `id` INT PRIMARY KEY COMMENT '库存记录ID',
    `city` VARCHAR(32) NOT NULL COMMENT '仓库所在城市',
    `sku_name` VARCHAR(128) NOT NULL COMMENT 'SKU商品名称',
    `category` VARCHAR(64) NOT NULL COMMENT '商品品类',
    `stock_qty` INT NOT NULL COMMENT '当前在库库存(台)',
    `safety_stock` INT NOT NULL COMMENT '安全库存红线(台)',
    `backlog_orders` INT NOT NULL COMMENT '缺货积压订单数',
    INDEX `idx_inv_city` (`city`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='区域核心仓储实时库存表';

-- 3. 企业 SOP 合规制度知识库
CREATE TABLE IF NOT EXISTS `sop_documents` (
    `doc_id` VARCHAR(32) PRIMARY KEY COMMENT 'SOP文档编号',
    `title` VARCHAR(200) NOT NULL COMMENT '制度标题',
    `category` VARCHAR(64) NOT NULL COMMENT '制度分类',
    `content` TEXT NOT NULL COMMENT '制度条款正文',
    `updated_at` VARCHAR(32) NOT NULL COMMENT '更新时间'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='企业SOP合规制度知识库';

-- 4. Human-in-the-Loop 高危动作人工审批单表
CREATE TABLE IF NOT EXISTS `hitl_approvals` (
    `id` VARCHAR(64) PRIMARY KEY COMMENT '审批单号',
    `action_type` VARCHAR(64) NOT NULL COMMENT '高危动作类型',
    `target` VARCHAR(255) NOT NULL COMMENT '作用目标对象',
    `amount_or_qty` DECIMAL(12, 2) NOT NULL COMMENT '涉及金额(元)或调拨数量(台)',
    `reason` TEXT NOT NULL COMMENT '申请原因与SOP依据',
    `risk_level` VARCHAR(16) NOT NULL COMMENT '风险等级 MEDIUM/HIGH',
    `status` VARCHAR(16) NOT NULL COMMENT '审批状态 PENDING/APPROVED/REJECTED',
    `created_at` VARCHAR(32) NOT NULL COMMENT '提交时间',
    `decided_at` VARCHAR(32) NULL COMMENT '审批决策时间',
    INDEX `idx_hitl_status_created` (`status`, `created_at`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COLLATE=utf8mb4_unicode_ci COMMENT='Human-in-the-Loop高危动作审批单表';
