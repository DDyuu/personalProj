from app.kb.embedder import EMBED_DIM, FakeEmbedder, build_embedder


def test_fake_embedder_is_deterministic_and_normalized():
    emb = FakeEmbedder()
    v1, v2 = emb.embed(["呆滞库存处理", "呆滞库存处理"])
    assert v1 == v2
    assert len(v1) == EMBED_DIM
    assert abs(sum(x * x for x in v1) - 1.0) < 1e-6


def test_build_embedder_falls_back_without_model_dir():
    assert isinstance(build_embedder(""), FakeEmbedder)


def test_build_embedder_falls_back_when_model_missing(tmp_path):
    assert isinstance(build_embedder(str(tmp_path / "no-such-model")), FakeEmbedder)
