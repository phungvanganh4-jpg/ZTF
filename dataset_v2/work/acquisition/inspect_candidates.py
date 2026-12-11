import numpy as np
x=np.load('dataset_v1/work/labels/candidate_index.npz',allow_pickle=False)
print(x.files)
for k in x.files:print(k,x[k].dtype,x[k].shape,x[k][:3])
