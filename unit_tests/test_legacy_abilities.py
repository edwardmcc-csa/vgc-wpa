import pytest
import torch
from torch import nn

from vgc_bench.src.policy import extend_legacy_abilities


def test_legacy_ability_rows_are_preserved():
    layer = nn.Embedding(323, 32)
    layer.register_load_state_dict_pre_hook(extend_legacy_abilities)
    old = torch.arange(322 * 32, dtype=torch.float32).reshape(322, 32)
    layer.load_state_dict({"weight": old})
    assert torch.equal(layer.weight[:322], old)
    assert torch.count_nonzero(layer.weight[-1]) == 0
    current = torch.ones(323, 32)
    layer.load_state_dict({"weight": current})
    assert torch.equal(layer.weight, current)
    for shape in [(321, 32), (322, 31)]:
        with pytest.raises(RuntimeError, match="size mismatch"):
            layer.load_state_dict({"weight": torch.ones(shape)})
