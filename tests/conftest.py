import datetime as dt
import gzip
import os

import pytest

from openline.checker import Checker
from openline.nanp import BlockTable

# A tiny hand-made block table so classifier tests don't depend on the bundled data.
FIXTURE = """\
#format\t1
#built\t{built}
#source\ttest fixture
#official_npas\t907,212,416
R\t671\tGU
P\t671\t200\t3000
R\t907\tAK
R\t212\tNY
R\t416\tON
O\t6563\tW\tCELLCO PARTNERSHIP DBA VERIZON WIRELESS
O\t9413\tC\tPAETEC BUSINESS LINES LLC
O\t3000\tI\tACS OF ANCHORAGE, INC.
O\t073H\tC\tTELNYX LLC
O\t5555\tC\tMETROPCS, INC.
O\t7777\t?\tMYSTERY TELECOM
O\t8821\tI\t=EVIL()
O\t4444\tW\tSPOK, INC.
P\t907\t200\t3000
B\t907\t202\t6563,6563,6563,6563,6563,9413,6563,073H,5555,
P\t907\t203\t7777
P\t212\t736\t3000
P\t416\t200\t6563
P\t907\t204\t8821
P\t907\t205\t4444
"""


def make_table(tmp_path, built=None, name="blocks.txt.gz"):
    built = built or dt.date.today().isoformat()
    path = os.path.join(str(tmp_path), name)
    with gzip.open(path, "wb") as fh:
        fh.write(FIXTURE.format(built=built).encode())
    return BlockTable(path)


@pytest.fixture
def table(tmp_path):
    return make_table(tmp_path)


@pytest.fixture
def checker(table):
    return Checker("US", table=table)
