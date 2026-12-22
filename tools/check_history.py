"""Read-only comparison of stock firmware with the K11+ update history.
Only test version fields printed by the vacuum. No files are modified or rebuilt.
"""
import hashlib
from pathlib import Path
import zipfile

STOCK = Path(__file__).resolve().parents[1] / 'stock.img'
MARCH = {
    '03_bt_mcu_update.img': '84fc0b964ec9646608ef1aecf064b731',
    '04_uboot_update.img': 'e1a310e9de5676f5700a99da722c46d5',
    '05_kernel_update.img': '92303e3e7b4cfe870fe39dde1542d19b',
    '06_app_update.img': '69bc5d2d07dfc4db40ab45ee044cd242',
    '07_rootfs_update.img': '37023fc5577e13e59e07980f885fa16b',
}

def main():
    if hashlib.sha256(STOCK.read_bytes()).hexdigest() != 'd32d271848d9658c260216b3066b09308ae6b1cca7b02560171314047c2b2b6f':
        raise ValueError('Unexpected reference release')
    with zipfile.ZipFile(STOCK) as z:
        if set(z.namelist()) != set(MARCH):
            raise ValueError('Unexpected stock file list')
        print('Logged 1.1.107.250912 vs vendor 1.1.116.260508')
        print('Compare against logged checksums after accounting for the release field.')
        print('Only the 1.1.116 archive is available. These are consistency checks.')
        for name, old in MARCH.items():
            checksum, data = z.read(name).split(b'\n',1)
            if checksum != b'hash='+hashlib.md5(data).hexdigest().encode():
                raise ValueError('Unexpected reference component')
            lines = data.split(b'\n',9)
            if lines[2] != b'version=1.1.116.260508':
                raise ValueError('Unknown version field')
            lines[2] = b'version=1.1.107.250912'
            matches = hashlib.md5(b'\n'.join(lines)).hexdigest() == old
            print(f'{name:26} {len(lines[-1]):9} bytes   {"consistent" if matches else "different"}')
            if matches != (name != '06_app_update.img'):
                raise ValueError(f'Unexpected historical comparison for {name}')
if __name__ == '__main__':
    main()
