CREATE UNIQUE INDEX annotation_active_row_hash_uidx ON ref.annotation (row_hash) WHERE is_active;
CREATE UNIQUE INDEX import_batch_succeeded_uidx ON etl.import_batch (source, source_version)
    WHERE status = 'succeeded';

CREATE INDEX gene_alias_norm_idx ON ref.gene_alias (alias_norm);
CREATE INDEX gene_alias_norm_prefix_idx ON ref.gene_alias (alias_norm text_pattern_ops);
CREATE INDEX annotation_active_protein_idx ON ref.annotation (protein_id) WHERE is_active;
CREATE INDEX annotation_positive_go_protein_idx ON ref.annotation (go_id, protein_id)
    WHERE is_active AND NOT is_not;
CREATE INDEX gene_protein_protein_idx ON ref.gene_protein (protein_id);
CREATE INDEX gene_set_member_gene_idx ON app.gene_set_member (gene_id);
CREATE INDEX import_issue_batch_type_idx ON etl.import_issue (batch_id, issue_type);
