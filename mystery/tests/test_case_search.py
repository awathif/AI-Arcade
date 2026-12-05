from mystery.case_search import search_case_files


def test_keyword_case_file_search_returns_ranked_passages_with_sources():
    results = search_case_files("greenhouse latch storm", limit=3)
    assert results
    assert results[0]["source"].endswith("police_notes.md")
    assert "greenhouse" in results[0]["text"].lower()
    assert len(results) <= 3


def test_case_file_search_returns_no_result_for_unmatched_terms():
    assert search_case_files("zebra submarine", limit=3) == []
