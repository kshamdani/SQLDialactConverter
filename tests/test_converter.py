import io
import sqlite3
import unittest
from unittest import mock

from sql_dialect_converter import convert, convert_sql
from sql_dialect_converter.cli import main


def lite(sql):
    return convert_sql(sql, "sqlite")


def pg(sql):
    return convert_sql(sql, "postgres")


class TopToLimit(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(lite("SELECT TOP 5 * FROM users"), "SELECT * FROM users LIMIT 5")

    def test_parenthesized(self):
        self.assertEqual(lite("SELECT TOP (10) id FROM t"), "SELECT id FROM t LIMIT 10")

    def test_lowercase(self):
        self.assertEqual(lite("select top 5 * from t"), "select * from t LIMIT 5")

    def test_with_order_by(self):
        self.assertEqual(lite("SELECT TOP 3 name FROM t ORDER BY name DESC"),
                         "SELECT name FROM t ORDER BY name DESC LIMIT 3")

    def test_distinct_before_top(self):
        self.assertEqual(lite("SELECT DISTINCT TOP 5 city FROM t"),
                         "SELECT DISTINCT city FROM t LIMIT 5")

    def test_trailing_semicolon(self):
        self.assertEqual(lite("SELECT TOP 1 * FROM t;"), "SELECT * FROM t LIMIT 1;")

    def test_multiple_statements(self):
        self.assertEqual(lite("SELECT TOP 1 a FROM t; SELECT TOP 2 b FROM u;"),
                         "SELECT a FROM t LIMIT 1; SELECT b FROM u LIMIT 2;")

    def test_subquery_in_from(self):
        self.assertEqual(lite("SELECT * FROM (SELECT TOP 5 id FROM t ORDER BY id) AS x"),
                         "SELECT * FROM (SELECT id FROM t ORDER BY id LIMIT 5) AS x")

    def test_nested_top_at_both_levels(self):
        self.assertEqual(lite("SELECT TOP 2 * FROM (SELECT TOP 5 id FROM t) x"),
                         "SELECT * FROM (SELECT id FROM t LIMIT 5) x LIMIT 2")

    def test_subquery_in_where(self):
        self.assertEqual(lite("SELECT * FROM a WHERE id IN (SELECT TOP 1 id FROM b)"),
                         "SELECT * FROM a WHERE id IN (SELECT id FROM b LIMIT 1)")

    def test_cte(self):
        self.assertEqual(lite("WITH c AS (SELECT TOP 5 * FROM t) SELECT * FROM c"),
                         "WITH c AS (SELECT * FROM t LIMIT 5) SELECT * FROM c")

    def test_trailing_line_comment_kept_after_limit(self):
        self.assertEqual(lite("SELECT TOP 5 * FROM t -- latest\n"),
                         "SELECT * FROM t LIMIT 5 -- latest\n")

    def test_multiline_formatting_preserved(self):
        self.assertEqual(lite("SELECT TOP 5\n    id,\n    name\nFROM t"),
                         "SELECT\n    id,\n    name\nFROM t LIMIT 5")

    def test_variable_count(self):
        self.assertEqual(lite("SELECT TOP @n * FROM t"), "SELECT * FROM t LIMIT @n")

    def test_percent_left_unchanged_with_warning(self):
        r = convert("SELECT TOP 10 PERCENT * FROM t")
        self.assertEqual(r.sql, "SELECT TOP 10 PERCENT * FROM t")
        self.assertEqual(len(r.warnings), 1)

    def test_with_ties_left_unchanged_with_warning(self):
        r = convert("SELECT TOP 3 WITH TIES * FROM t ORDER BY x")
        self.assertEqual(r.sql, "SELECT TOP 3 WITH TIES * FROM t ORDER BY x")
        self.assertTrue(r.warnings)

    def test_union_branches_left_unchanged_with_warning(self):
        sql = "SELECT TOP 1 a FROM t UNION SELECT TOP 1 b FROM u"
        r = convert(sql)
        self.assertEqual(r.sql, sql)
        self.assertTrue(r.warnings)

    def test_top_inside_string_literal_untouched(self):
        sql = "SELECT 'SELECT TOP 5 x' AS s FROM t"
        self.assertEqual(lite(sql), sql)


class CurrentTimestamp(unittest.TestCase):
    def test_getdate(self):
        self.assertEqual(lite("SELECT GETDATE()"), "SELECT CURRENT_TIMESTAMP")
        self.assertEqual(pg("SELECT GETDATE()"), "SELECT CURRENT_TIMESTAMP")

    def test_lowercase_and_inner_spaces(self):
        self.assertEqual(lite("select getdate( )"), "select CURRENT_TIMESTAMP")

    def test_alias_and_where(self):
        self.assertEqual(lite("SELECT GETDATE() AS now FROM t WHERE c < GETDATE()"),
                         "SELECT CURRENT_TIMESTAMP AS now FROM t WHERE c < CURRENT_TIMESTAMP")

    def test_default_constraint(self):
        self.assertEqual(lite("created DATETIME DEFAULT GETDATE()"),
                         "created DATETIME DEFAULT CURRENT_TIMESTAMP")

    def test_sysdatetime(self):
        self.assertEqual(pg("SELECT SYSDATETIME()"), "SELECT CURRENT_TIMESTAMP")

    def test_getutcdate_per_dialect(self):
        self.assertEqual(lite("SELECT GETUTCDATE()"), "SELECT CURRENT_TIMESTAMP")
        self.assertEqual(pg("SELECT GETUTCDATE()"),
                         "SELECT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')")

    def test_in_string_and_comment_untouched(self):
        sql = "SELECT 'GETDATE()' -- GETDATE()\n/* GETDATE() */"
        self.assertEqual(lite(sql), sql)


class IsnullToCoalesce(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(lite("SELECT ISNULL(a, 0) FROM t"), "SELECT COALESCE(a, 0) FROM t")

    def test_nested(self):
        self.assertEqual(lite("SELECT ISNULL(ISNULL(a, b), 'x')"),
                         "SELECT COALESCE(COALESCE(a, b), 'x')")

    def test_with_alias_and_aggregate(self):
        self.assertEqual(lite("SELECT ISNULL(SUM(x), 0) AS total FROM t"),
                         "SELECT COALESCE(SUM(x), 0) AS total FROM t")

    def test_space_before_paren(self):
        self.assertEqual(lite("SELECT isnull (a,0)"), "SELECT COALESCE (a,0)")

    def test_is_null_predicate_untouched(self):
        sql = "SELECT * FROM t WHERE a IS NULL AND b IS NOT NULL"
        self.assertEqual(lite(sql), sql)

    def test_column_named_isnull_untouched(self):
        self.assertEqual(lite("SELECT isnull FROM t"), "SELECT isnull FROM t")

    def test_in_string_and_comment_untouched(self):
        sql = "SELECT 'ISNULL(a,b)' /* ISNULL(a,b) */"
        self.assertEqual(lite(sql), sql)

    def test_qualified_name_untouched(self):
        sql = "SELECT s.ISNULL(a)"
        self.assertEqual(lite(sql), sql)


class LenToLength(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(lite("SELECT LEN(name) FROM t"), "SELECT LENGTH(name) FROM t")

    def test_nested_functions(self):
        self.assertEqual(lite("SELECT LEN(LTRIM(RTRIM(x)))"), "SELECT LENGTH(LTRIM(RTRIM(x)))")

    def test_combined_with_isnull_and_empty_string(self):
        self.assertEqual(lite("SELECT LEN(ISNULL(a, ''))"), "SELECT LENGTH(COALESCE(a, ''))")


class CharindexReordering(unittest.TestCase):
    def test_sqlite_instr(self):
        self.assertEqual(lite("SELECT CHARINDEX('a', name) FROM t"),
                         "SELECT INSTR(name, 'a') FROM t")

    def test_postgres_strpos(self):
        self.assertEqual(pg("SELECT CHARINDEX('a', name) FROM t"),
                         "SELECT STRPOS(name, 'a') FROM t")

    def test_comma_inside_string_literal(self):
        self.assertEqual(lite("SELECT CHARINDEX(',', col)"), "SELECT INSTR(col, ',')")

    def test_nested_call_with_commas_in_argument(self):
        self.assertEqual(lite("SELECT CHARINDEX(',', SUBSTRING(x, 1, 10))"),
                         "SELECT INSTR(SUBSTRING(x, 1, 10), ',')")

    def test_in_where_clause(self):
        self.assertEqual(lite("WHERE CHARINDEX('@', email) > 0"), "WHERE INSTR(email, '@') > 0")

    def test_nested_charindex(self):
        self.assertEqual(lite("SELECT CHARINDEX('a', CHARINDEX('b', c))"),
                         "SELECT INSTR(INSTR(c, 'b'), 'a')")

    def test_three_argument_form_warns_and_is_unchanged(self):
        r = convert("SELECT CHARINDEX('a', name, 5)")
        self.assertEqual(r.sql, "SELECT CHARINDEX('a', name, 5)")
        self.assertEqual(len(r.warnings), 1)


class IifToCase(unittest.TestCase):
    def test_simple(self):
        self.assertEqual(lite("SELECT IIF(a > 1, 'big', 'small')"),
                         "SELECT CASE WHEN a > 1 THEN 'big' ELSE 'small' END")

    def test_nested_iif(self):
        self.assertEqual(lite("SELECT IIF(a>1, IIF(b>1, 'x','y'), 'z')"),
                         "SELECT CASE WHEN a>1 THEN CASE WHEN b>1 THEN 'x' ELSE 'y' END ELSE 'z' END")

    def test_function_calls_inside_condition(self):
        self.assertEqual(lite("SELECT IIF(LEN(a) > 3, 'long', 'short') AS size"),
                         "SELECT CASE WHEN LENGTH(a) > 3 THEN 'long' ELSE 'short' END AS size")

    def test_works_together_with_isnull(self):
        self.assertEqual(pg("SELECT IIF(ISNULL(a, 0) = 0, 'none', 'some')"),
                         "SELECT CASE WHEN COALESCE(a, 0) = 0 THEN 'none' ELSE 'some' END")

    def test_wrong_argument_count_warns(self):
        r = convert("SELECT IIF(a, b)")
        self.assertEqual(r.sql, "SELECT IIF(a, b)")
        self.assertTrue(r.warnings)

    def test_leading_line_comment_in_argument_is_preserved(self):
        out = lite("SELECT IIF(a > 1, -- check\n 'y', 'n')")
        self.assertEqual(out, "SELECT CASE WHEN a > 1 THEN -- check\n 'y' ELSE 'n' END")

    def test_trailing_line_comment_in_argument_does_not_swallow_rest(self):
        out = lite("SELECT IIF(a > 1, 'y' -- yes\n, 'n')")
        self.assertEqual(out, "SELECT CASE WHEN a > 1 THEN 'y' -- yes\n ELSE 'n' END")


class Identifiers(unittest.TestCase):
    def test_bracket_to_double_quote(self):
        self.assertEqual(lite("SELECT [first name] FROM [users]"),
                         'SELECT "first name" FROM "users"')

    def test_escaped_closing_bracket(self):
        self.assertEqual(lite("SELECT [a]]b]"), 'SELECT "a]b"')

    def test_double_quote_inside_bracket_is_escaped(self):
        self.assertEqual(lite('SELECT [a"b]'), 'SELECT "a""b"')

    def test_bracket_text_in_string_untouched(self):
        sql = "SELECT '[not an identifier]'"
        self.assertEqual(lite(sql), sql)

    def test_existing_double_quoted_identifier_untouched(self):
        sql = 'SELECT "TOP", "GETDATE()" FROM t'
        self.assertEqual(lite(sql), sql)


class SchemaPrefixAndHints(unittest.TestCase):
    def test_dbo_prefix_removed(self):
        self.assertEqual(lite("SELECT * FROM dbo.users u JOIN DBO.orders o ON u.id = o.uid"),
                         "SELECT * FROM users u JOIN orders o ON u.id = o.uid")

    def test_bracketed_dbo_prefix_removed(self):
        self.assertEqual(lite("SELECT * FROM [dbo].[users]"), 'SELECT * FROM "users"')

    def test_other_schema_kept(self):
        self.assertEqual(lite("SELECT * FROM sales.orders"), "SELECT * FROM sales.orders")

    def test_three_part_name_left_alone(self):
        self.assertEqual(lite("SELECT * FROM mydb.dbo.t"), "SELECT * FROM mydb.dbo.t")

    def test_nolock_removed(self):
        self.assertEqual(lite("SELECT * FROM users WITH (NOLOCK) WHERE id = 1"),
                         "SELECT * FROM users WHERE id = 1")

    def test_nolock_with_alias_and_newline(self):
        self.assertEqual(lite("FROM users AS u WITH (nolock)\nWHERE 1=1"),
                         "FROM users AS u\nWHERE 1=1")

    def test_cte_with_is_not_mistaken_for_hint(self):
        sql = "WITH c AS (SELECT 1) SELECT * FROM c"
        self.assertEqual(lite(sql), sql)


class NationalStringPrefix(unittest.TestCase):
    def test_n_prefix_removed(self):
        self.assertEqual(lite("WHERE name = N'Jos\u00e9'"), "WHERE name = 'Jos\u00e9'")

    def test_escaped_quote_inside_n_string(self):
        self.assertEqual(lite("SELECT N'it''s'"), "SELECT 'it''s'")

    def test_column_named_n_untouched(self):
        self.assertEqual(lite("SELECT n, 'x' FROM t"), "SELECT n, 'x' FROM t")


class WarningsAndApi(unittest.TestCase):
    def test_clean_sql_has_no_warnings(self):
        self.assertEqual(convert("SELECT a FROM t").warnings, [])

    def test_unsupported_function_warns(self):
        r = convert("SELECT DATEADD(day, 1, c) FROM t")
        self.assertEqual(r.sql, "SELECT DATEADD(day, 1, c) FROM t")
        self.assertTrue(any("DATEADD" in w for w in r.warnings))

    def test_plus_string_concat_warns(self):
        r = convert("SELECT first + ' ' + last FROM t")
        self.assertTrue(any("concatenation" in w for w in r.warnings))

    def test_numeric_plus_does_not_warn(self):
        self.assertEqual(convert("SELECT a + 1 FROM t").warnings, [])

    def test_unknown_dialect_raises(self):
        with self.assertRaises(ValueError):
            convert("SELECT 1", "oracle")

    def test_dialect_aliases(self):
        self.assertEqual(convert_sql("SELECT CHARINDEX('a', b)", "postgresql"),
                         "SELECT STRPOS(b, 'a')")

    def test_conversion_is_idempotent(self):
        once = lite("SELECT TOP 5 ISNULL(a, 0), IIF(b > 1, 'x', 'y') FROM dbo.t WITH (NOLOCK)")
        self.assertEqual(lite(once), once)

    def test_unterminated_string_does_not_crash(self):
        self.assertEqual(lite("SELECT 'oops"), "SELECT 'oops")

    def test_empty_input(self):
        self.assertEqual(lite(""), "")


class EndToEnd(unittest.TestCase):
    QUERY = """SELECT TOP 10
    [o].[OrderId],
    ISNULL([c].[Name], 'n/a') AS Customer,
    IIF(LEN([o].[Note]) > 0, 'Y', 'N') AS HasNote,
    GETDATE() AS RunAt
FROM dbo.Orders AS o WITH (NOLOCK)
JOIN dbo.Customers c ON c.Id = o.CustomerId
ORDER BY o.OrderId DESC;"""

    def test_realistic_query_sqlite(self):
        expected = """SELECT
    "o"."OrderId",
    COALESCE("c"."Name", 'n/a') AS Customer,
    CASE WHEN LENGTH("o"."Note") > 0 THEN 'Y' ELSE 'N' END AS HasNote,
    CURRENT_TIMESTAMP AS RunAt
FROM Orders AS o
JOIN Customers c ON c.Id = o.CustomerId
ORDER BY o.OrderId DESC LIMIT 10;"""
        self.assertEqual(lite(self.QUERY), expected)

    def test_converted_sqlite_output_actually_runs(self):
        con = sqlite3.connect(":memory:")
        con.executescript("""
            CREATE TABLE Customers (Id INTEGER, Name TEXT);
            CREATE TABLE Orders (OrderId INTEGER, CustomerId INTEGER, Note TEXT);
            INSERT INTO Customers VALUES (1, 'Ada'), (2, NULL);
            INSERT INTO Orders VALUES (1, 1, 'rush'), (2, 2, ''), (3, 1, NULL);
        """)
        rows = con.execute(lite(self.QUERY)).fetchall()
        self.assertEqual(len(rows), 3)
        self.assertEqual([r[0] for r in rows], [3, 2, 1])           # ORDER BY ... DESC
        self.assertEqual(rows[1][1], "n/a")                          # ISNULL -> COALESCE
        self.assertEqual([r[2] for r in rows], ["N", "N", "Y"])  # IIF / LEN
        con.close()


class Cli(unittest.TestCase):
    def run_cli(self, argv, stdin):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("sys.stdin", io.StringIO(stdin)), \
                mock.patch("sys.stdout", out), mock.patch("sys.stderr", err):
            code = main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_stdin_to_stdout(self):
        code, out, err = self.run_cli(["-d", "postgres"], "SELECT TOP 1 * FROM t")
        self.assertEqual((code, out, err), (0, "SELECT * FROM t LIMIT 1\n", ""))

    def test_strict_mode_fails_on_warnings(self):
        code, _, err = self.run_cli(["--strict"], "SELECT TOP 1 PERCENT * FROM t")
        self.assertEqual(code, 2)
        self.assertIn("warning:", err)


if __name__ == "__main__":
    unittest.main()
