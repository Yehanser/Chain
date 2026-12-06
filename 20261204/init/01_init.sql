-- ============================================================
-- 示例电商库初始化脚本（SQL 查询工具教学演示用）
-- 容器首次启动时自动执行
-- ============================================================
-- 关键：显式声明客户端字符集，否则中文会按 latin1 解释造成双重编码
SET NAMES utf8mb4;

USE demo_shop;

-- 关闭外键检查，方便重复执行
SET FOREIGN_KEY_CHECKS = 0;

DROP TABLE IF EXISTS order_items;
DROP TABLE IF EXISTS orders;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS customers;

SET FOREIGN_KEY_CHECKS = 1;

-- ---------------- 客户表 ----------------
CREATE TABLE customers (
    id            INT PRIMARY KEY AUTO_INCREMENT COMMENT '客户ID',
    name          VARCHAR(50)  NOT NULL COMMENT '客户姓名',
    city          VARCHAR(50)  NOT NULL COMMENT '所在城市',
    phone         VARCHAR(20)  NOT NULL COMMENT '联系电话',
    signup_date   DATE         NOT NULL COMMENT '注册日期'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='客户表';

-- ---------------- 商品表 ----------------
CREATE TABLE products (
    id            INT PRIMARY KEY AUTO_INCREMENT COMMENT '商品ID',
    name          VARCHAR(100) NOT NULL COMMENT '商品名称',
    category      VARCHAR(50)  NOT NULL COMMENT '商品分类',
    price         DECIMAL(10,2) NOT NULL COMMENT '售价',
    stock         INT          NOT NULL DEFAULT 0 COMMENT '库存'
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='商品表';

-- ---------------- 订单表 ----------------
CREATE TABLE orders (
    id            INT PRIMARY KEY AUTO_INCREMENT COMMENT '订单ID',
    customer_id   INT          NOT NULL COMMENT '客户ID',
    order_date    DATE         NOT NULL COMMENT '下单日期',
    status        VARCHAR(20)  NOT NULL COMMENT '订单状态: paid/completed/cancelled',
    CONSTRAINT fk_orders_customer FOREIGN KEY (customer_id) REFERENCES customers(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='订单表';

-- ---------------- 订单明细表 ----------------
CREATE TABLE order_items (
    id            INT PRIMARY KEY AUTO_INCREMENT COMMENT '明细ID',
    order_id      INT          NOT NULL COMMENT '订单ID',
    product_id    INT          NOT NULL COMMENT '商品ID',
    quantity      INT          NOT NULL COMMENT '购买数量',
    unit_price    DECIMAL(10,2) NOT NULL COMMENT '成交单价',
    CONSTRAINT fk_items_order FOREIGN KEY (order_id) REFERENCES orders(id),
    CONSTRAINT fk_items_product FOREIGN KEY (product_id) REFERENCES products(id)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4 COMMENT='订单明细表';

-- ============================================================
-- 种子数据
-- ============================================================
INSERT INTO customers (id, name, city, phone, signup_date) VALUES
(1, '张伟',   '北京', '13800000001', '2026-01-05'),
(2, '李娜',   '上海', '13800000002', '2026-01-12'),
(3, '王强',   '深圳', '13800000003', '2026-02-03'),
(4, '刘洋',   '杭州', '13800000004', '2026-02-18'),
(5, '陈静',   '成都', '13800000005', '2026-03-07'),
(6, '杨帆',   '西安', '13800000006', '2026-03-21'),
(7, '赵敏',   '上海', '13800000007', '2026-04-02'),
(8, '孙磊',   '北京', '13800000008', '2026-05-15'),
(9, '周婷',   '深圳', '13800000009', '2026-06-09'),
(10, '吴昊',  '杭州', '13800000010', '2026-07-20');

INSERT INTO products (id, name, category, price, stock) VALUES
(1, '无线蓝牙耳机', '电子产品', 299.00, 120),
(2, '机械键盘',     '电子产品', 459.00, 80),
(3, '深度学习入门', '图书',     89.00, 200),
(4, 'LangGraph 实战', '图书',   79.00, 150),
(5, '人体工学椅',   '家居',     899.00, 30),
(6, '桌面台灯',     '家居',     129.00, 90),
(7, 'USB-C 扩展坞', '电子产品', 199.00, 60),
(8, '收纳盒套装',   '家居',     59.00, 300);

INSERT INTO orders (id, customer_id, order_date, status) VALUES
(1,  1, '2026-01-15', 'completed'),
(2,  2, '2026-01-22', 'completed'),
(3,  3, '2026-02-10', 'completed'),
(4,  4, '2026-02-25', 'paid'),
(5,  1, '2026-03-05', 'completed'),
(6,  5, '2026-03-18', 'completed'),
(7,  6, '2026-04-01', 'cancelled'),
(8,  2, '2026-04-12', 'completed'),
(9,  7, '2026-05-06', 'completed'),
(10, 3, '2026-05-19', 'paid'),
(11, 8, '2026-06-02', 'completed'),
(12, 4, '2026-06-15', 'completed'),
(13, 9, '2026-07-08', 'completed'),
(14, 5, '2026-07-21', 'cancelled'),
(15, 10,'2026-08-03', 'completed'),
(16, 1, '2026-08-17', 'paid'),
(17, 6, '2026-09-09', 'completed'),
(18, 7, '2026-09-23', 'completed'),
(19, 8, '2026-10-11', 'completed'),
(20, 9, '2026-11-02', 'completed');

INSERT INTO order_items (order_id, product_id, quantity, unit_price) VALUES
(1,  1, 1, 299.00),
(1,  6, 1, 129.00),
(2,  2, 1, 459.00),
(2,  3, 2, 89.00),
(3,  3, 1, 89.00),
(3,  4, 1, 79.00),
(4,  7, 2, 199.00),
(5,  5, 1, 899.00),
(6,  4, 1, 79.00),
(6,  8, 2, 59.00),
(7,  1, 1, 299.00),
(8,  2, 1, 459.00),
(8,  6, 1, 129.00),
(9,  3, 3, 89.00),
(9,  4, 1, 79.00),
(10, 7, 1, 199.00),
(10, 1, 1, 299.00),
(11, 5, 1, 899.00),
(11, 6, 1, 129.00),
(12, 2, 2, 459.00),
(12, 8, 1, 59.00),
(13, 3, 2, 89.00),
(13, 4, 2, 79.00),
(14, 1, 1, 299.00),
(15, 7, 3, 199.00),
(15, 8, 2, 59.00),
(16, 6, 2, 129.00),
(16, 5, 1, 899.00),
(17, 4, 1, 79.00),
(17, 3, 1, 89.00),
(18, 2, 1, 459.00),
(18, 7, 1, 199.00),
(19, 5, 1, 899.00),
(19, 1, 2, 299.00),
(20, 3, 1, 89.00),
(20, 4, 1, 79.00);
