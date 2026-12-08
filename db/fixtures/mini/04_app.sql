-- Werkzeug generate_password_hash('password') with a distinct salt for each demo account.
INSERT INTO app.app_user (username, role, password_hash, created_at) VALUES
    ('alice', 'researcher', 'scrypt:32768:8:1$0yaH15esB3PxGLFT$b9e10cf6b2e7a0bccb1704b1c1cd346d94e96e33a9f84a2dae5ce2c2863c2210156f6e55e21b42753a13d001db31af88022da70568e131fabcb789330b50f708', '2025-01-07 00:00Z'),
    ('bob', 'researcher', 'scrypt:32768:8:1$biyYu4MeC7Og4IoW$aac8e86bb6dcd744aa9db9ce96e916f923e1d08f42c3f9132d65f9ca456534a876838246959683117034dbd01a15cc7b409a512f30e19c770e3c7a15555f2586', '2025-01-07 00:00Z'),
    ('admin', 'maintainer', 'scrypt:32768:8:1$16nRbgNkUuf6jGt7$e819f27d51cd1ce8cfebf2f7861c5ce7e5ff66e4e624020b2dafc0b1ff542befde3c9e7f8338fb307b1974f87970f057751a2ed828d8c4e1781d8df51c96e617', '2025-01-07 00:00Z');

INSERT INTO app.gene_set (owner_id, name, description, is_public, created_at, updated_at) VALUES
    (1, 'Repair A', 'First comparison set', false, '2025-01-07 00:00Z', '2025-01-07 00:00Z'),
    (1, 'Repair B', 'Second comparison set', false, '2025-01-07 00:00Z', '2025-01-07 00:00Z'),
    (2, 'Public repair', 'Shared by Bob', true, '2025-01-07 00:00Z', '2025-01-07 00:00Z');

INSERT INTO app.gene_set_member (set_id, gene_id, added_at, input_identifier)
SELECT v.set_id, g.gene_id, timestamptz '2025-01-07 00:00Z', g.symbol
FROM (VALUES (1, 1), (1, 2), (1, 3), (2, 2), (2, 3), (2, 4), (3, 6), (3, 11)) v(set_id, gene_id)
JOIN ref.gene g USING (gene_id);

INSERT INTO app.local_note (gene_id, protein_id, annotation_id, body, author_id, updated_by, updated_at) VALUES
    (1, NULL, NULL, '核对两个证据来源。', 3, 3, '2025-01-07 00:00Z'),
    (NULL, 1, NULL, '典型条目用于蛋白详情测试。', 3, 3, '2025-01-07 00:00Z'),
    (NULL, NULL, 1, '该注释在第二版仍然可见。', 3, 3, '2025-01-07 00:00Z');
