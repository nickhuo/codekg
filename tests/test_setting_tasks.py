from codekg.evaluation.setting_tasks import (
    affected_files,
    defined_settings,
    deletion_diff,
)

DEFINITION = """public interface DbConfig {

    @Config("org.killbill.db.max.active")
    @Default("10")
    int getMaxActive();

    @Config("org.killbill.db.max.active.pools")
    int getPools();
}
"""
SOURCES = {
    "app/src/main/java/DbConfig.java": DEFINITION,
    "app/src/main/java/Pool.java": "int size = config.getMaxActive();",
    "app/src/main/java/Other.java": "int pools = config.getPools(); // org.killbill.db.max.active.pools",
    "deploy/start.sh": "export KB_org_killbill_db_max_active=$DB_MAX",
    "deploy/compose.yml": "environment: [DB_MAX=5]",
}


def test_affected_files_cover_every_spelling_but_not_longer_names() -> None:
    setting = next(s for s in defined_settings(SOURCES) if s.name == "org.killbill.db.max.active")
    assert setting.getter == "getMaxActive"
    assert affected_files(setting, SOURCES, {"DB_MAX"}) == [
        "app/src/main/java/Pool.java",
        "deploy/compose.yml",
        "deploy/start.sh",
    ]
    diff = deletion_diff(setting, DEFINITION)
    assert "-    int getMaxActive();" in diff
    assert "-    int getPools();" not in diff
