"""Create a local FP16 render graph, leaving downloaded checkpoints unchanged."""
from pathlib import Path
import sys

root=Path(__file__).resolve().parent/'speech'/'studio'
sys.path[:0]=[str(root/'build'),str(root/'runtime')]
import onnx
from onnxruntime.transformers.float16 import convert_float_to_float16,DEFAULT_OP_BLOCK_LIST

source=onnx.load(root/'warping_spade.onnx')
graph=convert_float_to_float16(source,keep_io_types=True,op_block_list=DEFAULT_OP_BLOCK_LIST+["GridSample"])
# Downsample before copying back to the CPU. Keep the 3D sampling grids in
# float32 so ONNX Runtime can execute those kernels on CUDA too.
from onnx import helper as h, TensorProto as T
graph.graph.initializer.extend([h.make_tensor('camera_size',T.INT64,[4],[1,3,358,358]),
                                h.make_tensor('white',T.FLOAT,[1],[255.])])
graph.graph.node.extend([
    h.make_node('Resize',['out','','','camera_size'],['camera'],mode='linear'),
    h.make_node('Mul',['camera','white'],['scaled']),
    h.make_node('Transpose',['scaled'],['ordered'],perm=[0,2,3,1]),
    h.make_node('Cast',['ordered'],['rgb'],to=T.UINT8)])
del graph.graph.output[:]
graph.graph.output.extend([h.make_tensor_value_info('rgb',T.UINT8,[1,358,358,3])])
onnx.save(graph,root/'camera16.onnx')

