"""Mide la memoria real de Video Depth Anything (asignada vs reservada vs nvidia-smi).

Uso: python medir_vram.py <repo> <salida> [--sdpa] [args extra para run.py]
--sdpa sustituye en memoria (sin tocar archivos) la atencion ingenua por
torch.nn.functional.scaled_dot_product_attention.
"""
import os
import runpy
import subprocess
import sys
import threading
import time

repo, out = sys.argv[1], sys.argv[2]
extra = sys.argv[3:]
use_sdpa = "--sdpa" in extra
extra = [a for a in extra if a != "--sdpa"]

os.chdir(repo)
sys.path.insert(0, repo)

import torch
import torch.nn.functional as F


def smi_used():
    r = subprocess.run(
        ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
        capture_output=True, text=True)
    return int(r.stdout.strip().splitlines()[0])


base_smi = smi_used()
peak_smi = base_smi
stop = False


def poll():
    global peak_smi
    while not stop:
        try:
            peak_smi = max(peak_smi, smi_used())
        except Exception:
            pass
        time.sleep(0.25)


if use_sdpa:
    from video_depth_anything.dinov2_layers import attention as dino_att
    from video_depth_anything.motion_module import attention as mm_att

    def dino_forward(self, x):
        B, N, C = x.shape
        qkv = self.qkv(x).reshape(B, N, 3, self.num_heads, C // self.num_heads).permute(2, 0, 3, 1, 4)
        x = F.scaled_dot_product_attention(qkv[0], qkv[1], qkv[2])
        x = x.transpose(1, 2).reshape(B, N, C)
        return self.proj_drop(self.proj(x))

    def mm_attention(self, query, key, value, attention_mask=None):
        assert not (self.upcast_attention or self.upcast_softmax)
        hs = F.scaled_dot_product_attention(query, key, value, attn_mask=attention_mask)
        return self.reshape_batch_dim_to_heads(hs)

    dino_att.Attention.forward = dino_forward
    mm_att.CrossAttention._attention = mm_attention

sys.argv = ["run.py", "--encoder", "vits", "--output_dir", out, "--save_npz"] + extra
torch.cuda.reset_peak_memory_stats()
th = threading.Thread(target=poll, daemon=True)
th.start()
t0 = time.time()
try:
    runpy.run_path("run.py", run_name="__main__")
finally:
    dt = time.time() - t0
    stop = True
    mib = 1024 * 1024
    print("\n=== MEDICION ===")
    print("modo:", "sdpa" if use_sdpa else "base", "| args:", extra)
    print(f"tiempo_total_s: {dt:.1f}")
    print(f"torch_pico_asignado_MiB: {torch.cuda.max_memory_allocated() / mib:.0f}")
    print(f"torch_pico_reservado_MiB: {torch.cuda.max_memory_reserved() / mib:.0f}")
    print(f"smi_base_MiB: {base_smi} | smi_pico_MiB: {peak_smi} | smi_delta_MiB: {peak_smi - base_smi}")
