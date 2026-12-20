# SQL Dialect Converter
<<<<<<< HEAD
 
Old SQL Server queries, translated for SQLite and PostgreSQL, without disturbing the parts that were never broken.
 
Every legacy SQL Server codebase has the same set of habits. `SELECT TOP 10` at the start of a query. `GETDATE()` in every default value. `ISNULL` wrapped around half the columns. Square brackets around names that never needed them. Moving to SQLite or PostgreSQL means finding every one of these by hand, usually across thousands of lines and several hundred files.
 
This tool does the mechanical part of that job and is honest about the rest. It converts what it can convert safely, leaves alone what it cannot, and prints a warning for anything that deserves a human look.
 
## A quick look
 
Before, in Transact SQL:
 
=======

Old SQL Server queries, translated for SQLite and PostgreSQL, without disturbing the parts that were never broken.

Every legacy SQL Server codebase has the same set of habits. `SELECT TOP 10` at the start of a query. `GETDATE()` in every default value. `ISNULL` wrapped around half the columns. Square brackets around names that never needed them. Moving to SQLite or PostgreSQL means finding every one of these by hand, usually across thousands of lines and several hundred files.

This tool does the mechanical part of that job and is honest about the rest. It converts what it can convert safely, leaves alone what it cannot, and prints a warning for anything that deserves a human look.

## A quick look

Before, in Transact SQL:

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
```sql
SELECT TOP 10
    [o].[OrderId],
    ISNULL([c].[Name], 'n/a') AS Customer,
    IIF(LEN([o].[Note]) > 0, 'Y', 'N') AS HasNote,
    GETDATE() AS RunAt
FROM dbo.Orders AS o WITH (NOLOCK)
JOIN dbo.Customers c ON c.Id = o.CustomerId
ORDER BY o.OrderId DESC;
```
<<<<<<< HEAD
 
After, for SQLite:
 
=======

After, for SQLite:

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
```sql
SELECT
    "o"."OrderId",
    COALESCE("c"."Name", 'n/a') AS Customer,
    CASE WHEN LENGTH("o"."Note") > 0 THEN 'Y' ELSE 'N' END AS HasNote,
    CURRENT_TIMESTAMP AS RunAt
FROM Orders AS o
JOIN Customers c ON c.Id = o.CustomerId
ORDER BY o.OrderId DESC LIMIT 10;
```
<<<<<<< HEAD
 
Notice that the layout, the casing of your own identifiers and the line breaks all survive. Only the constructs that had to change were changed.
 
## Getting started
 
You need Python 3.8 or newer. There are no third party dependencies at all.
 
```bash
pip install -e .
```
 
Convert a file from the command line:
 
```bash
python -m sql_dialect_converter legacy.sql -d sqlite -o modern.sql
```
 
Or pipe text through it:
 
```bash
echo "SELECT TOP 3 ISNULL(b,0), CHARINDEX('x', c) FROM dbo.t" | python -m sql_dialect_converter -d postgres
```
 
which prints:
 
```sql
SELECT COALESCE(b,0), STRPOS(c, 'x') FROM t LIMIT 3
```
 
Add `--strict` and the exit status becomes 2 whenever something could not be converted, which makes the tool easy to use in a build pipeline. Warnings always go to stderr, so they never end up inside your converted SQL.
 
From Python:
 
```python
from sql_dialect_converter import convert, convert_sql
 
result = convert("SELECT TOP 5 * FROM dbo.users", "sqlite")
result.sql        # 'SELECT * FROM users LIMIT 5'
result.warnings   # []
 
convert_sql("SELECT GETUTCDATE()", "postgres")
# "SELECT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')"
```
 
The accepted dialect names are `sqlite` and `postgres`, with `sqlite3`, `postgresql` and `pg` as aliases.
 
## The rulebook
 
Ten conversions, each one documented and tested.
 
**1. TOP becomes LIMIT**
 
=======

Notice that the layout, the casing of your own identifiers and the line breaks all survive. Only the constructs that had to change were changed.

## Getting started

You need Python 3.8 or newer. There are no third party dependencies at all.

```bash
pip install -e .
```

Convert a file from the command line:

```bash
python -m sql_dialect_converter legacy.sql -d sqlite -o modern.sql
```

Or pipe text through it:

```bash
echo "SELECT TOP 3 ISNULL(b,0), CHARINDEX('x', c) FROM dbo.t" | python -m sql_dialect_converter -d postgres
```

which prints:

```sql
SELECT COALESCE(b,0), STRPOS(c, 'x') FROM t LIMIT 3
```

Add `--strict` and the exit status becomes 2 whenever something could not be converted, which makes the tool easy to use in a build pipeline. Warnings always go to stderr, so they never end up inside your converted SQL.

From Python:

```python
from sql_dialect_converter import convert, convert_sql

result = convert("SELECT TOP 5 * FROM dbo.users", "sqlite")
result.sql        # 'SELECT * FROM users LIMIT 5'
result.warnings   # []

convert_sql("SELECT GETUTCDATE()", "postgres")
# "SELECT (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')"
```

The accepted dialect names are `sqlite` and `postgres`, with `sqlite3`, `postgresql` and `pg` as aliases.

## The rulebook

Ten conversions, each one documented and tested.

**1. TOP becomes LIMIT**

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
```sql
SELECT TOP 5 * FROM users          becomes   SELECT * FROM users LIMIT 5
SELECT TOP (10) id FROM t          becomes   SELECT id FROM t LIMIT 10
SELECT DISTINCT TOP 5 city FROM t  becomes   SELECT DISTINCT city FROM t LIMIT 5
```
<<<<<<< HEAD
 
The `TOP` clause is removed and `LIMIT` is added at the end of that particular `SELECT`: before the next semicolon, before the parenthesis that closes a subquery or CTE, or at the end of the input. Every `SELECT` is handled on its own, so `TOP` at three nesting levels converts correctly at all three. A trailing comment stays where it was, after the new `LIMIT`.
 
**2. Current time**
 
=======

The `TOP` clause is removed and `LIMIT` is added at the end of that particular `SELECT`: before the next semicolon, before the parenthesis that closes a subquery or CTE, or at the end of the input. Every `SELECT` is handled on its own, so `TOP` at three nesting levels converts correctly at all three. A trailing comment stays where it was, after the new `LIMIT`.

**2. Current time**

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
```sql
GETDATE(), SYSDATETIME()           becomes   CURRENT_TIMESTAMP
GETUTCDATE(), SYSUTCDATETIME()     becomes   CURRENT_TIMESTAMP                           (SQLite)
                                   becomes   (CURRENT_TIMESTAMP AT TIME ZONE 'UTC')     (PostgreSQL)
```
<<<<<<< HEAD
 
SQLite already stores `CURRENT_TIMESTAMP` in UTC, so the UTC variants need no extra work there. PostgreSQL needs the explicit time zone expression.
 
**3. ISNULL becomes COALESCE**
 
```sql
ISNULL(ISNULL(a, b), 'x')          becomes   COALESCE(COALESCE(a, b), 'x')
```
 
Only function calls are renamed. The predicate `a IS NULL` and a column that happens to be called `isnull` are left alone.
 
**4. LEN becomes LENGTH**
 
```sql
LEN(LTRIM(RTRIM(x)))               becomes   LENGTH(LTRIM(RTRIM(x)))
```
 
**5. CHARINDEX swaps its arguments**
 
=======

SQLite already stores `CURRENT_TIMESTAMP` in UTC, so the UTC variants need no extra work there. PostgreSQL needs the explicit time zone expression.

**3. ISNULL becomes COALESCE**

```sql
ISNULL(ISNULL(a, b), 'x')          becomes   COALESCE(COALESCE(a, b), 'x')
```

Only function calls are renamed. The predicate `a IS NULL` and a column that happens to be called `isnull` are left alone.

**4. LEN becomes LENGTH**

```sql
LEN(LTRIM(RTRIM(x)))               becomes   LENGTH(LTRIM(RTRIM(x)))
```

**5. CHARINDEX swaps its arguments**

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
```sql
CHARINDEX('@', email)              becomes   INSTR(email, '@')        (SQLite)
CHARINDEX('@', email)              becomes   STRPOS(email, '@')       (PostgreSQL)
```
<<<<<<< HEAD
 
SQL Server asks for the needle first. SQLite and PostgreSQL ask for the haystack first. The arguments are split on top level commas only, so `CHARINDEX(',', SUBSTRING(x, 1, 10))` comes out right, and so does a `CHARINDEX` nested inside another one.
 
**6. IIF becomes CASE**
 
```sql
IIF(a > 1, IIF(b > 1, 'x', 'y'), 'z')
 
becomes
 
CASE WHEN a > 1 THEN CASE WHEN b > 1 THEN 'x' ELSE 'y' END ELSE 'z' END
```
 
**7. Square brackets become double quotes**
 
=======

SQL Server asks for the needle first. SQLite and PostgreSQL ask for the haystack first. The arguments are split on top level commas only, so `CHARINDEX(',', SUBSTRING(x, 1, 10))` comes out right, and so does a `CHARINDEX` nested inside another one.

**6. IIF becomes CASE**

```sql
IIF(a > 1, IIF(b > 1, 'x', 'y'), 'z')

becomes

CASE WHEN a > 1 THEN CASE WHEN b > 1 THEN 'x' ELSE 'y' END ELSE 'z' END
```

**7. Square brackets become double quotes**

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
```sql
[first name]                       becomes   "first name"
[a]]b]                             becomes   "a]b"
```
<<<<<<< HEAD
 
**8. The dbo prefix disappears**
 
=======

**8. The dbo prefix disappears**

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
```sql
dbo.users, [dbo].[users]           becomes   users, "users"
sales.orders                       stays     sales.orders
```
<<<<<<< HEAD
 
Neither target has a `dbo` schema by default. Other schema names are kept.
 
**9. Locking hints are removed**
 
```sql
FROM users WITH (NOLOCK)           becomes   FROM users
```
 
`READUNCOMMITTED` gets the same treatment. A CTE that begins with `WITH c AS (...)` is not mistaken for a hint.
 
**10. The N prefix on strings is dropped**
 
=======

Neither target has a `dbo` schema by default. Other schema names are kept.

**9. Locking hints are removed**

```sql
FROM users WITH (NOLOCK)           becomes   FROM users
```

`READUNCOMMITTED` gets the same treatment. A CTE that begins with `WITH c AS (...)` is not mistaken for a hint.

**10. The N prefix on strings is dropped**

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
```sql
N'Jose'                            becomes   'Jose'
N'it''s'                           becomes   'it''s'
```
<<<<<<< HEAD
 
## Why not just use regular expressions?
 
Because SQL is full of traps for them.
 
Consider `SELECT 'SELECT TOP 5 x' AS label`. A regular expression sees a `TOP` and rewrites it, corrupting your string. Consider `CHARINDEX(',', SUBSTRING(x, 1, 10))`. A regular expression that splits arguments on commas cuts the call into the wrong pieces, because one comma is inside quotes and two are inside a nested call. Consider a comment that says `/* remember to remove GETDATE() here */`. Rewriting that is harmless but wrong.
 
So this tool reads SQL the way a database would, in three stages:
 
1. A tokenizer splits the input into whitespace, comments (including nested block comments), strings, quoted identifiers, bracketed identifiers, words, numbers and punctuation.
2. A series of small passes works on that token list. Each pass handles one idea: identifiers, schema prefixes, hints, simple renames, calls that need their arguments rearranged, and finally `TOP`. The `TOP` pass walks from the end of the input toward the start, which guarantees that inner subqueries are finished before the outer query measures where its own scope ends.
3. The tokens are joined back together. Anything that was not changed keeps its exact original spacing.
 
The result is that strings, comments and quoted identifiers are never modified, and function arguments are always split correctly, however deeply they nest.
 
## What it tells you about instead of guessing
 
When the tool recognises a construct but cannot translate it faithfully, it leaves the text as it was and adds a warning.
 
=======

## Why not just use regular expressions?

Because SQL is full of traps for them.

Consider `SELECT 'SELECT TOP 5 x' AS label`. A regular expression sees a `TOP` and rewrites it, corrupting your string. Consider `CHARINDEX(',', SUBSTRING(x, 1, 10))`. A regular expression that splits arguments on commas cuts the call into the wrong pieces, because one comma is inside quotes and two are inside a nested call. Consider a comment that says `/* remember to remove GETDATE() here */`. Rewriting that is harmless but wrong.

So this tool reads SQL the way a database would, in three stages:

1. A tokenizer splits the input into whitespace, comments (including nested block comments), strings, quoted identifiers, bracketed identifiers, words, numbers and punctuation.
2. A series of small passes works on that token list. Each pass handles one idea: identifiers, schema prefixes, hints, simple renames, calls that need their arguments rearranged, and finally `TOP`. The `TOP` pass walks from the end of the input toward the start, which guarantees that inner subqueries are finished before the outer query measures where its own scope ends.
3. The tokens are joined back together. Anything that was not changed keeps its exact original spacing.

The result is that strings, comments and quoted identifiers are never modified, and function arguments are always split correctly, however deeply they nest.

## What it tells you about instead of guessing

When the tool recognises a construct but cannot translate it faithfully, it leaves the text as it was and adds a warning.

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
* `TOP n PERCENT` and `TOP n WITH TIES`, which have no `LIMIT` equivalent.
* `TOP` inside one branch of a `UNION`, `INTERSECT` or `EXCEPT`. A trailing `LIMIT` would apply to the whole combined query, which changes the meaning.
* `CHARINDEX` with a start position, and `IIF` with the wrong number of arguments.
* Functions with no simple equivalent: `DATEADD`, `DATEDIFF`, `DATEPART`, `DATENAME`, `CONVERT`, `FORMAT`, `STUFF`, `NEWID`, `EOMONTH` and `DATEFROMPARTS`.
* A `+` placed next to a string literal. That is almost certainly string concatenation, which should become `||` or `CONCAT`, but without column types the tool cannot be sure enough to rewrite it.
<<<<<<< HEAD
 
## Honest limitations
 
This is a syntax translator, not a semantic one. A converted query will parse, but you should still check that it means the same thing. In particular:
 
=======

## Honest limitations

This is a syntax translator, not a semantic one. A converted query will parse, but you should still check that it means the same thing. In particular:

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
* `ISNULL` returns the type of its first argument, while `COALESCE` follows type precedence rules.
* `LEN` ignores trailing spaces. `LENGTH` counts them.
* `CHARINDEX` follows the column collation, which is usually case insensitive. `INSTR` and `STRPOS` are case sensitive.
* `GETDATE()` is the server's local time. `CURRENT_TIMESTAMP` is UTC in SQLite and a session time zone value in PostgreSQL.
* Three part names such as `mydb.dbo.t`, and linked server names, are left alone.
* A `SELECT` ends at a semicolon, an unmatched closing parenthesis or the end of the input. Scripts that depend on `GO` batch separators and have no semicolons should be split into separate statements first.
* Not covered at all: variables and `DECLARE`, `@@IDENTITY` and `@@ROWCOUNT`, `OUTPUT`, `MERGE`, `CROSS APPLY`, stored procedures, `IDENTITY` columns, and `OFFSET ... FETCH`.
* Keywords inserted by the converter are upper case. Everything else keeps its original casing.
<<<<<<< HEAD
 
## Tests
 
```bash
python -m unittest discover -s tests -v
```
 
There are 78 tests, and they use only the standard library. Each rule is tested on its own and in combination with the others. The edge cases include:
 
=======

## Tests

```bash
python -m unittest discover -s tests -v
```

There are 78 tests, and they use only the standard library. Each rule is tested on its own and in combination with the others. The edge cases include:

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
* nested `TOP`, `IIF` and `CHARINDEX`
* subqueries and CTEs
* commas and keywords hidden inside strings and comments
* both target dialects
* every warning path
* idempotence, meaning that converting already converted output changes nothing
* the command line interface, including strict mode
<<<<<<< HEAD
 
One test goes further than comparing strings. It converts the sample query above, loads a small database into an in memory SQLite connection and runs the result, checking the rows that come back.
 
## Project layout
 
=======

One test goes further than comparing strings. It converts the sample query above, loads a small database into an in memory SQLite connection and runs the result, checking the rows that come back.

## Project layout

>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
```text
sql_dialect_converter/
    converter.py     tokenizer, rewrite passes and the public convert functions
    cli.py           command line interface
    __main__.py      lets you run it with python -m
tests/
    test_converter.py
.github/workflows/
    tests.yml        runs the suite on every push
```
<<<<<<< HEAD
 
## License
 MIT License
Copyright (c) 2026

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
=======

## License

MIT
>>>>>>> 8fe83e77d3991018d369f2641d6808b1e6bf7cb2
