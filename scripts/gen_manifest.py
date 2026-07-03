import hashlib, os, json

# Compute project-relative model directory and output path
script_dir = os.path.dirname(os.path.abspath(__file__))
project_root = os.path.dirname(script_dir)
models_dir = os.path.join(project_root, 'models')
manifest = []

files = ['encoder.onnx', 'decoder.onnx', 'joiner.onnx', 'tokens.txt', 'silero_vad.onnx']
for fname in files:
    p = os.path.join(models_dir, fname)
    if os.path.exists(p):
        with open(p, 'rb') as fh:
            sha256 = hashlib.sha256(fh.read()).hexdigest()
        size = os.path.getsize(p)
        manifest.append({
            'name': fname,
            'path': os.path.join('models', fname).replace('\\', '/'),
            'sha256': sha256,
            'size_bytes': size,
            'load_status': 'OK'
        })
    else:
        manifest.append({
            'name': fname,
            'path': os.path.join('models', fname).replace('\\', '/'),
            'sha256': None,
            'size_bytes': 0,
            'load_status': 'MISSING'
        })

out = os.path.join(project_root, 'models_manifest.json')
json.dump({'models': manifest}, open(out, 'w'), indent=2)
print('models_manifest.json written')
for m in manifest:
    sha_preview = m['sha256'][:16] + '...' if m['sha256'] else 'N/A'
    print(f"  {m['name']:<30}  {m['size_bytes']//1024:>8} KB  {sha_preview}")
