"""Optional deployment members of the contract (0.13): data files, data directories, data problems, read by the
deployment script (policy-lab-deploy ``deployer.sh``), not by the engine."""

from openfisca_policy_app.engine import Country, DataDirectory

from .fake_country import FakeCountry


def test_defaults_are_empty():
    country = FakeCountry()
    options = country.default_options()
    assert country.data_files() == {}
    assert country.data_directories(options) == []
    assert country.data_problems(options) == []


def test_members_are_declared_on_the_contract():
    for name in ("data_files", "data_directories", "data_problems"):
        assert name in vars(Country), name


def test_an_adapter_overrides_them():
    class WithData(FakeCountry):
        def data_directories(self, options):
            return [DataDirectory(name="products", variable="PRODUCTS", source="/data/products",
                                  include=["2021/current"])]

        def data_problems(self, options):
            return ["current dataset missing"]

    country = WithData()
    options = country.default_options()
    (directory,) = country.data_directories(options)
    assert directory == {"name": "products", "variable": "PRODUCTS", "source": "/data/products",
                         "include": ["2021/current"]}
    assert country.data_problems(options) == ["current dataset missing"]
    assert country.data_files() == {}
