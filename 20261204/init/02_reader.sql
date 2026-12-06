-- ============================================================
-- 只读账号（供 SQL 查询工具连接使用）
-- 说明：01_init.sql 只在数据卷首次初始化时执行；
--       若容器已存在，请手动执行本文件或重建数据卷。
-- ============================================================
CREATE USER IF NOT EXISTS 'reader'@'%' IDENTIFIED BY 'reader123456';
GRANT SELECT ON demo_shop.* TO 'reader'@'%';
FLUSH PRIVILEGES;
