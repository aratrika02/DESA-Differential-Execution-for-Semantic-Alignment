from fault_localization.parsing import ParseError, extract_json, parse_explore
from fault_localization.scheduler import ActionHistory, SearchAction, SearchQueue, action_valid
from fault_localization.scorer import parse_score

P = {"enable": True, "basic": 1, "decomposition": 2, "related_file": 2}


def A(name, **kw):
    return SearchAction.make(name, kw)


def test_priority_and_counts():
    q, h = SearchQueue(P), ActionHistory()
    a, b, c = A("search_class", class_name="X"), A("search_callable", query_name="y"), A("search_class", class_name="Z")
    for x in (a, b):
        q.push(x); h.add(x)
    q.push(c, 2); h.add(c)
    assert q.pop() == c                      # decomposition priority first
    q.push(c, 2)
    h.add(b); h.add(b)                       # b proposed twice more: count 3
    q.resort(h)
    assert q.pop() == b and q.pop() == c and q.pop() == a


def test_fifo_ties_and_none_args():
    q = SearchQueue(P)
    a, b = A("search_callable", query_name="a", file_path=None), A("search_callable", query_name="b")
    q.push(a); q.push(b)
    assert q.pop() == a
    assert a == A("search_callable", query_name="a")


def test_action_valid_cross_check():
    h = ActionHistory()
    h.add(A("search_callable", query_name="Foo"))
    assert not action_valid(A("search_class", class_name="Foo"), h)
    assert action_valid(A("search_class", class_name="Foo", file_path="a.py"), h)
    h.add(A("search_class", class_name="Bar", file_path="b.py"))
    assert not action_valid(A("search_callable", query_name="Bar", file_path="b.py"), h)


def test_json_extraction_variants():
    assert extract_json('```json\n{"a": 1}\n```') == {"a": 1}
    assert extract_json('Sure! {"a": {"b": "}"}} trailing') == {"a": {"b": "}"}}
    try:
        extract_json("no json")
        assert False
    except ParseError:
        pass


def test_parse_explore_normalises():
    text = '''{"observation_feedback": "o", "potential_bug_locations": [{"file_path": "/repo__x/a.py", "class_name": "C", "method_name": "m"}],
    "new_search_actions": [{"action": "search_class", "action_input": {"class_name": "C", "file_path": null}},
                           {"action": "search_method_in_class", "action_input": {"class_name": "C"}},
                           {"action": "rm_rf", "action_input": {}},
                           {"action": "search_callable", "action_input": "{\\"query_name\\": \\"f\\"}"}]}'''
    obs, pbs, actions, dropped = parse_explore(text)
    assert pbs[0]["file_path"] == "a.py"
    assert [str(a) for a in actions] == ["search_class(class_name='C')", "search_callable(query_name='f')"]
    assert len(dropped) == 2


def test_parse_score():
    assert parse_score("85") == 85
    assert parse_score("Score: 90.") == 90
    assert parse_score("I think 250 or 7") == 7
    assert parse_score("high") is None
