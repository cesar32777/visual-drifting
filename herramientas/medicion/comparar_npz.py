import sys
import numpy as np

a = np.load(sys.argv[1])["depths"].astype(np.float64)
b = np.load(sys.argv[2])["depths"].astype(np.float64)
print("forma:", a.shape, b.shape, "| rango base:", a.min(), a.max())
d = np.abs(a - b)
rng = a.max() - a.min()
print(f"dif_max: {d.max():.5f} ({100 * d.max() / rng:.3f}% del rango)")
print(f"dif_media: {d.mean():.6f} ({100 * d.mean() / rng:.4f}% del rango)")
print(f"dif_p99: {np.percentile(d, 99):.5f} ({100 * np.percentile(d, 99) / rng:.3f}% del rango)")
