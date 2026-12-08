INSERT INTO ref.species (taxon_id, scientific_name, common_name)
VALUES (9606, 'Homo sapiens', 'human');

-- Default GAF-to-ECO map, https://purl.obolibrary.org/obo/eco/gaf-eco-mapping.txt
INSERT INTO ref.evidence_code (code, category, eco_id, label) VALUES
    ('EXP', 'experimental',    'ECO:0000269', '实验证据'),
    ('IDA', 'experimental',    'ECO:0000314', '直接测定'),
    ('IPI', 'experimental',    'ECO:0000353', '物理相互作用'),
    ('IMP', 'experimental',    'ECO:0000315', '突变表型'),
    ('IGI', 'experimental',    'ECO:0000316', '遗传相互作用'),
    ('IEP', 'experimental',    'ECO:0000270', '表达模式'),
    ('HTP', 'high_throughput', 'ECO:0006056', '高通量实验'),
    ('HDA', 'high_throughput', 'ECO:0007005', '高通量直接测定'),
    ('HMP', 'high_throughput', 'ECO:0007001', '高通量突变表型'),
    ('HGI', 'high_throughput', 'ECO:0007003', '高通量遗传相互作用'),
    ('HEP', 'high_throughput', 'ECO:0007007', '高通量表达模式'),
    ('IBA', 'phylogenetic',    'ECO:0000318', '祖先的生物学特征'),
    ('IBD', 'phylogenetic',    'ECO:0000319', '后代的生物学特征'),
    ('IKR', 'phylogenetic',    'ECO:0000320', '关键残基'),
    ('IRD', 'phylogenetic',    'ECO:0000321', '快速分化'),
    ('ISS', 'computational',   'ECO:0000250', '序列或结构相似性'),
    ('ISO', 'computational',   'ECO:0000266', '序列直系同源'),
    ('ISA', 'computational',   'ECO:0000247', '序列比对'),
    ('ISM', 'computational',   'ECO:0000255', '序列模型'),
    ('IGC', 'computational',   'ECO:0000317', '基因组背景'),
    ('RCA', 'computational',   'ECO:0000245', '经审查的计算分析'),
    ('TAS', 'author',          'ECO:0000304', '可追溯的作者陈述'),
    ('NAS', 'author',          'ECO:0000303', '不可追溯的作者陈述'),
    ('IC',  'curator',         'ECO:0000305', '策展者推断'),
    ('ND',  'curator',         'ECO:0000307', '尚无生物学数据'),
    ('IEA', 'electronic',      'ECO:0000501', '电子注释');
