import pytest
import nova_long_frozen_seed as s

def test_seed_missing(tmp_path):
    with pytest.raises(ValueError,match="SEED_PACK_MISSING"):s.load(tmp_path/"missing.zip")

def test_seed_wrong_digest(tmp_path):
    p=tmp_path/"seed.zip";p.write_bytes(b"untrusted")
    with pytest.raises(ValueError,match="SEED_PACK_HASH"):s.load(p)

def test_seed_size_before_read(tmp_path):
    p=tmp_path/"seed.zip"
    with p.open("wb") as h:h.truncate(s.MAX_PACK+1)
    with pytest.raises(ValueError,match="SEED_PACK_SIZE"):s.load(p)
