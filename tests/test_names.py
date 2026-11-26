"""A paper's own method name and its own code repository, on cases the census of 93 papers turned up."""

from provenome.pipeline import method_name
from provenome.sources import github


def test_method_before_a_colon():
    assert method_name("HyenaDNA: Long-Range Genomic Sequence Modeling", "We present HyenaDNA ...") == "HyenaDNA"


def test_a_field_term_the_abstract_defines_is_not_the_method():
    # One-shot Empirical Privacy Estimation for Federated Learning defines "(DP)" and names no method of its own.
    abstract = "Privacy estimation techniques for differentially private (DP) algorithms are useful. We present a novel method."
    assert method_name("One-shot Empirical Privacy Estimation for Federated Learning", abstract) is None
    # A Real-World WebAgent defines "(HTML)" but its contribution is in the title.
    abstract = "We introduce WebAgent, an agent that completes tasks on real websites. It reads raw HyperText Markup Language (HTML)."
    assert method_name("A Real-World WebAgent with Planning", abstract) == "WebAgent"


def test_names_the_paper_introduces():
    abstract = "We propose a new model. We call it ConvNova (ConvNova). Unlike state space models (SSM), ConvNova uses convolutions."
    assert method_name("Revisiting Convolution Architecture in the Realm of DNA Foundation Models", abstract) == "ConvNova"
    abstract = "We explore the possibility of learning a universal simulator (UniSim) of real-world interaction."
    assert method_name("Learning Interactive Real-World Simulators", abstract) == "UniSim"
    abstract = "Moreover, FastGen can be deployed without fine-tuning. In our experiments, FastGen reduces GPU memory."
    assert method_name("Model Tells You What to Discard", abstract) == "FastGen"


def test_other_peoples_names_are_not_the_method():
    abstract = "We fine-tune models through OpenAI's APIs. OpenAI models and Llama models both lose their safety."
    assert method_name("Fine-tuning Aligned Language Models Compromises Safety", abstract) is None


def test_repository_named_after_the_method_wins():
    urls = ["https://github.com/someone/tool", "https://github.com/Aalto-QuML/ClimODE"]
    assert github.pick_repo(urls, "Project page at https://yogeshverma1998.github.io/ClimODE", "ClimODE: Climate", "ClimODE") \
        == "https://github.com/Aalto-QuML/ClimODE"


def test_project_page_points_to_the_repository(monkeypatch):
    # DiffMatch's LaTeX links only code it builds on; its own code is behind the project page in the arXiv comments.
    monkeypatch.setattr(github, "exists", lambda url: url.endswith("ku-cvlab/DiffMatch"))
    got = github.pick_repo(["https://github.com/PruneTruong/DenseMatching"],
                           "ICLR 2024 (Oral), Project page is available at https://ku-cvlab.github.io/DiffMatch/",
                           "Diffusion Model for Dense Matching", "DiffMatch")
    assert got == "https://github.com/ku-cvlab/DiffMatch"
