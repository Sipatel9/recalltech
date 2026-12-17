-- Fictional sample records for the tests. Dates are relative to now(),
-- so "today", "this week" and "days in stock" always behave the same.
INSERT INTO product_categories (category_key, category_name) VALUES
    ('phone', 'Phones'), ('tablet', 'Tablets'), ('laptop', 'Laptops');

INSERT INTO storage_locations (storage_id, storage_name) VALUES
    (1, 'Shelf A'), (2, 'Drawer 2'), (3, 'Box 3');
SELECT setval('storage_locations_storage_id_seq', 10);

-- Real Business devices
INSERT INTO devices (device_id, category, brand, model, colour, storage_capacity, imei, serial_number,
                     device_condition, status, purchase_price, asking_price, storage_id, record_type, created_at) VALUES
    (20, 'phone',  'Apple',   'iPhone 14',     'Deep Purple',      '128GB', '356789012345678', NULL,          'good',     'sold',     450, NULL, NULL, 'real', now() - interval '20 days'),
    (21, 'phone',  'Samsung', 'Galaxy S24',    'Onyx Black',       '256GB', '351234567890123', NULL,          'like_new', 'in_stock', 420, 560, 1,    'real', now() - interval '15 days'),
    (22, 'phone',  'Apple',   'iPhone 15 Pro', 'Natural Titanium', '256GB', NULL,              'F2LXK9QWERTY','good',     'in_stock', 600, 780, NULL, 'real', now() - interval '5 days'),
    (23, 'phone',  'Samsung', 'Galaxy A54',    'Awesome Lime',     '128GB', NULL,              NULL,          'good',     'sold',     150, NULL, 2,    'real', now() - interval '40 days'),
    (24, 'tablet', 'Apple',   'iPad Air 5',    'Blue',             '64GB',  NULL,              NULL,          'fair',     'in_stock', 250, NULL, 3,    'real', now() - interval '75 days'),
    (25, 'phone',  'Google',  'Pixel 8',       'Obsidian',         '128GB', NULL,              NULL,          'good',     'sold',     280, NULL, NULL, 'real', now() - interval '30 days');

-- Demo devices (must never appear in Real Business answers)
INSERT INTO devices (device_id, category, brand, model, colour, storage_capacity, device_condition, status,
                     purchase_price, asking_price, storage_id, record_type) VALUES
    (1, 'phone', 'Apple',   'iPhone 16 Pro', 'Black', '128GB', 'good', 'sold',     500, NULL, 1, 'test'),
    (2, 'phone', 'Samsung', 'Galaxy S23',    'Black', '128GB', 'good', 'in_stock', 190, 300, 1, 'test');
SELECT setval('devices_device_id_seq', 100);

INSERT INTO customers (customer_id, customer_name, customer_type, shop_name, billing_address) VALUES
    (1, 'Test Buyer',    'individual', NULL,          '1 Test Street, Bolton'),
    (2, 'Bilal Example', 'individual', NULL,          NULL),
    (3, 'Ali Example',   'shopkeeper', 'Ali Mobiles', '5 Market Street, Bolton'),
    (4, 'Demo Person',   'individual', NULL,          '2 Demo Road');
SELECT setval('customers_customer_id_seq', 100);

INSERT INTO sales (sale_id, customer_id, sale_channel, sale_status, total_amount, sold_at, record_type) VALUES
    (31, 1, 'shopkeeper', 'completed', 600, now() - interval '1 hour', 'real'),
    (30, 2, 'direct',     'completed', 390, now() - interval '4 days', 'real'),
    (29, 3, 'shopkeeper', 'completed', 230, now() - interval '15 days', 'real'),
    (5,  4, 'facebook',   'completed', 640, now() - interval '10 days', 'test');
SELECT setval('sales_sale_id_seq', 100);

INSERT INTO sale_items (sale_id, device_id, sale_price) VALUES
    (31, 20, 600), (30, 25, 390), (29, 23, 230), (5, 1, 640);

-- Sale 29 already has an issued invoice
INSERT INTO real_invoices (sale_id, seller_snapshot, customer_snapshot, items_snapshot, sale_date, sale_channel, total_amount)
VALUES (29, '{"name": "Test Electronics Ltd"}', '{"customer_name": "Ali Example", "shop_name": "Ali Mobiles"}',
        '[{"device_id": 23, "brand": "Samsung", "model": "Galaxy A54", "sale_price": "230.00"}]',
        now() - interval '15 days', 'shopkeeper', 230);
