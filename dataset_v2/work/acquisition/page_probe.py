exec(open('dataset_v2/work/acquisition/inspect_parquet.py',encoding='utf-8-sig').read().split("for i in range(min(5")[0])
for j in range(f.metadata.row_group(0).num_columns):
 c=f.metadata.row_group(0).column(j);print(c.path_in_schema,c.has_offset_index,c.has_column_index,c.dictionary_page_offset,c.data_page_offset)
