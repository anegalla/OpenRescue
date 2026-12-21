from recovery.models import ScanResult
from recovery.result_store import ScanResultStore


def _candidate(name: str) -> ScanResult:
    return ScanResult(
        path=None,
        name=name,
        extension="jpg",
        size=12,
        mode="recovered",
        source_path="image.img",
        confidence="signature-bounded",
        sha256="abc123",
        offset=8,
    )


def test_result_store_paginates_all_results_and_preserves_selection() -> None:
    store = ScanResultStore()
    try:
        for index in range(2_010):
            store.add(_candidate(f"recovered_{index:05}.jpg"))
        store.commit()

        assert store.count("recovered") == 2_010
        first_page = store.page("recovered", "", 100, 0)
        last_page = store.page("recovered", "", 100, 2_000)
        assert len(first_page) == 100
        assert len(last_page) == 10

        store.set_selection("recovered", "recovered_020", True)
        selected_page = store.page("recovered", "recovered_020", 100, 0)
        assert len(selected_page) == 10
        assert all(result.selected for result in selected_page)
        assert store.selected_count() == 10

        first_selected = next(store.selected_recovery_candidates())
        assert first_selected.name == "recovered_02000.jpg"
        assert first_selected.result_id is not None
    finally:
        store.close()


def test_result_store_keeps_wildcards_literal_and_excludes_saved_candidates() -> None:
    store = ScanResultStore()
    try:
        result_id = store.add(_candidate("photo%_1.jpg"))
        store.add(_candidate("photo-extra.jpg"))
        store.commit()

        assert store.count("recovered", "%_") == 1
        store.set_selected(result_id, True)
        store.set_saved_path(result_id, "output/jpg/photo.jpg")

        assert store.selected_count() == 0
        assert list(store.selected_recovery_candidates()) == []
        saved = store.page("recovered", "photo%_", 10, 0)
        assert len(saved) == 1
        assert saved[0].path == "output/jpg/photo.jpg"
        assert not saved[0].selected
    finally:
        store.close()


def test_result_store_filters_saved_candidates_without_hiding_pending_results() -> None:
    store = ScanResultStore()
    try:
        saved_id = store.add(_candidate("recovered_00001.jpg"))
        store.add(_candidate("recovered_00002.jpg"))
        store.commit()
        store.set_saved_path(saved_id, "output/jpg/recovered_00001.jpg")

        assert store.count("recovered") == 2
        assert store.count("recovered", recovered_only=True) == 1
        saved = store.page("recovered", "", 10, 0, recovered_only=True)
        assert [item.name for item in saved] == ["recovered_00001.jpg"]
        assert store.page("recovered", "", 10, 0)[1].path is None
    finally:
        store.close()


def test_result_store_rejects_recovered_only_filter_for_existing_files() -> None:
    store = ScanResultStore()
    try:
        try:
            store.count("existing", recovered_only=True)
        except ValueError as error:
            assert "recovery results" in str(error)
        else:
            raise AssertionError("recovered-only filter accepted existing-file results")
    finally:
        store.close()
