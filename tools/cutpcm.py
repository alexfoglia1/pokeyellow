import sys

input = sys.argv[1]
output = sys.argv[2]

in_bytes = None
out_bytes = None
cut_ratio = float(sys.argv[3])
offset = int(sys.argv[4])

cut_ratio = 0.1 if cut_ratio < 0.1 else 1 if cut_ratio > 1 else cut_ratio 

with open(input, 'rb') as f:
    in_bytes = f.read(65535)

bytes_read = len(in_bytes)
bytes_write = int(round(bytes_read * cut_ratio))
print(f"Read {bytes_read} bytes")
print(f"Writing {cut_ratio} x {bytes_read} = {bytes_write} bytes starting from index {offset}")

with open(output, 'wb') as f:
    res = f.write(in_bytes[offset:offset + bytes_write])
    print(f"Written {res} bytes to {output}")

