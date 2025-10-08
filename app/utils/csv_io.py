import io, csv
from fastapi import UploadFile

async def import_csv_to_array(file: UploadFile):
    content = await file.read()
    text = content.decode("utf-8")
    reader = csv.DictReader(io.StringIO(text))
    return [row for row in reader]

def to_csv_bytes(objects, fields):
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fields, extrasaction="ignore")
    writer.writeheader()
    for o in objects:
        writer.writerow(o)
    return buf.getvalue().encode("utf-8")
