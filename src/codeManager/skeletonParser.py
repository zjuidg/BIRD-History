from __future__ import annotations
import sqlglot.expressions as SGE
from typing import List, Dict, Optional, Tuple, Union, Literal, Callable, Any, Set
from typeguard import typechecked

# Don't import Literal from sqlglot.expressions, it will cause import conflict with typing.Literal!
from ..debugger import debugger
from ..auxiliary import utils as utils

ColOrLitIns = (SGE.Column, SGE.Literal)

@typechecked
def columnValMask(t: Union[SGE.Column, SGE.Literal], alias_map: Dict[str, str]) -> None:
    if isinstance(t, SGE.Column):
        if t.table and t.table in alias_map:
            t.set("table", alias_map[t.table])
    else:
        t.set("this", "<val>")

def handleCompoundOp(whereThis: Union[SGE.And, SGE.Or, SGE.Not, SGE.Paren], alias_map: Dict[str, str]) -> None:
    if isinstance(whereThis, (SGE.And, SGE.Or)):
        handleFilterAndOr(whereThis, alias_map)
    elif isinstance(whereThis, (SGE.Not, SGE.Paren)):
        handleFilterNotParen(whereThis, alias_map)

def handleFilterNotParen(cond: Union[SGE.Paren, SGE.Not], alias_map: Dict[str, str]) -> None:
    condThis: SGE.Expression = cond.this
    if isinstance(condThis, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
        handleCompoundOp(condThis, alias_map)
    else:
        _conKnowSkeleton(condThis, alias_map)

def handleFilterAndOr(cond: Union[SGE.And, SGE.Or], alias_map: Dict[str, str]) -> None:
    leftThis: SGE.Expression = cond.this
    rightThis: SGE.Expression = cond.expression
    if isinstance(leftThis, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
        handleCompoundOp(leftThis, alias_map)
    else:
        _conKnowSkeleton(leftThis, alias_map)

    if isinstance(rightThis, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
        handleCompoundOp(rightThis, alias_map)
    else:
        _conKnowSkeleton(rightThis, alias_map)

@typechecked
def handleIf(sql_tree: SGE.If, alias_map: Dict[str, str]) -> None:
    cond: SGE.Expression = sql_tree.this
    if isinstance(cond, (SGE.And, SGE.Or, SGE.Not, SGE.Paren)):
        handleCompoundOp(cond, alias_map)
    else:
        _conKnowSkeleton(cond, alias_map)
    true_expr = sql_tree.args.get("true")
    if isinstance(true_expr, ColOrLitIns):
        columnValMask(true_expr, alias_map)
    else:
        handleCommonOps(true_expr, alias_map)
    false_expr = sql_tree.args.get("false")
    if isinstance(false_expr, ColOrLitIns):
        columnValMask(false_expr, alias_map)
    else:
        handleCommonOps(false_expr, alias_map)

@typechecked
def handleCommonOps(sql_tree: Optional[SGE.Expression], alias_map: Dict[str, str]) -> None:
    if sql_tree is None:
        return
    support_trivial_ops = (*ColOrLitIns, SGE.Null, SGE.Star, SGE.CurrentTimestamp)
    support_binary_ops = (SGE.Add, SGE.Sub, SGE.Mul, SGE.Div, SGE.Mod, SGE.DPipe)
    support_unary_ops = (SGE.Neg, SGE.Sum, SGE.Avg, SGE.Count, SGE.Max, SGE.Min, SGE.Ceil, SGE.Floor, SGE.Round, SGE.Substring, SGE.Cast, SGE.TimeToStr, SGE.TsOrDsToTimestamp, SGE.StrPosition)
    support_ternary_ops = (SGE.If, SGE.Case)
    support_special_ops = (SGE.Paren, SGE.Anonymous, SGE.Date)
    con_trivial_op, con_eq_biop, con_gl_biop, con_other_biop = getConKnowSupportOps()
    if not isinstance(sql_tree, (*support_trivial_ops, *support_binary_ops, *support_unary_ops, *support_ternary_ops, *support_special_ops, *con_trivial_op, *con_eq_biop, *con_gl_biop, *con_other_biop)):
        debugger.warning(f"[handleCommonOps] Unsupported calculation type: {type(sql_tree)}. Current SQL: {utils.getSQLStr(sql_tree)}")
        return
    
    # Handle special ops: Paren, trivial ops, condition ops, COUNT(DISTINCT col), IF, CASE, Anonymous, Date
    while isinstance(sql_tree, SGE.Paren):
        sql_tree = sql_tree.this
    if isinstance(sql_tree, support_trivial_ops):
        if isinstance(sql_tree, ColOrLitIns):
            columnValMask(sql_tree, alias_map)
        return
    if isinstance(sql_tree, (*con_trivial_op, *con_eq_biop, *con_gl_biop, *con_other_biop)):
        _conKnowSkeleton(sql_tree, alias_map)
        return
    if isinstance(sql_tree, SGE.Count) and isinstance(sql_tree.this, SGE.Distinct):
        distinct_exprs = sql_tree.this.expressions
        for expr in distinct_exprs:
            if isinstance(expr, ColOrLitIns):
                columnValMask(expr, alias_map)
            else:
                handleCommonOps(expr, alias_map)
        return
    if isinstance(sql_tree, SGE.If):
        handleIf(sql_tree, alias_map)
        return
    if isinstance(sql_tree, SGE.Case):
        for when_expr in sql_tree.args.get("ifs", []):
            handleIf(when_expr, alias_map)
        else_expr = sql_tree.args.get("default")
        if isinstance(else_expr, ColOrLitIns):
            columnValMask(else_expr, alias_map)
        else:
            handleCommonOps(else_expr, alias_map)
        return
    if isinstance(sql_tree, SGE.Anonymous):
        for expr in sql_tree.expressions:
            if isinstance(expr, ColOrLitIns):
                columnValMask(expr, alias_map)
            else:
                handleCommonOps(expr, alias_map)
        return
    if isinstance(sql_tree, SGE.Date):
        date_expr = sql_tree.this
        if isinstance(date_expr, SGE.Literal):
            # E.g., DATE('now')
            pass
        elif isinstance(date_expr, SGE.Column):
            columnValMask(date_expr, alias_map)
        else:
            handleCommonOps(date_expr, alias_map)
        return
    
    # Handle unary and binary ops
    left = sql_tree.this
    if isinstance(left, ColOrLitIns):
        columnValMask(left, alias_map)
    else:
        handleCommonOps(left, alias_map)
    if isinstance(sql_tree, support_unary_ops):
        return

    # binary ops
    right = sql_tree.expression
    if isinstance(right, ColOrLitIns):
        columnValMask(right, alias_map)
    else:
        handleCommonOps(right, alias_map)

@typechecked
def calKnowSkeleton(sql_str: str, alias_map: Dict[str, str]) -> str:
    sql_tree = utils.sqlStr2Tree(sql_str)
    support_trivial_ops = (*ColOrLitIns, SGE.Null, SGE.Star, SGE.CurrentTimestamp)
    support_binary_ops = (SGE.Add, SGE.Sub, SGE.Mul, SGE.Div, SGE.Mod, SGE.DPipe)
    support_unary_ops = (SGE.Neg, SGE.Sum, SGE.Avg, SGE.Count, SGE.Max, SGE.Min, SGE.Ceil, SGE.Floor, SGE.Round, SGE.Substring, SGE.Cast, SGE.TimeToStr, SGE.TsOrDsToTimestamp, SGE.StrPosition)
    support_ternary_ops = (SGE.If, SGE.Case)
    support_special_ops = (SGE.Alias, SGE.Paren, SGE.Anonymous, SGE.Date)
    con_trivial_op, con_eq_biop, con_gl_biop, con_other_biop = getConKnowSupportOps()
    if not isinstance(sql_tree, (*support_trivial_ops, *support_binary_ops, *support_unary_ops, *support_ternary_ops, *support_special_ops, *con_trivial_op, *con_eq_biop, *con_gl_biop, *con_other_biop)):
        debugger.warning(f"[calKnowSkeleton] Unsupported calculation type: {type(sql_tree)}. SQL: {sql_str}")
        return sql_str

    if isinstance(sql_tree, SGE.Alias):
        sql_tree = sql_tree.this
    while isinstance(sql_tree, SGE.Paren):
        sql_tree = sql_tree.this

    handleCommonOps(sql_tree, alias_map)
    return utils.getSQLStr(sql_tree)

@typechecked
def getConKnowSupportOps() -> Tuple[tuple, tuple, tuple, tuple]:
    trivial_op = (*ColOrLitIns, SGE.Null)
    eq_biop = (SGE.EQ, SGE.NEQ) # For numerical and categorical
    gl_biop = (SGE.GT, SGE.GTE, SGE.LT, SGE.LTE) # For numerical
    other_biop = (SGE.Like, SGE.In, SGE.Is, SGE.Between)
    return trivial_op, eq_biop, gl_biop, other_biop

@typechecked
def _conKnowSkeleton(sql_tree: SGE.Expression, alias_map: Dict[str, str]) -> None:
    trivial_op, eq_biop, gl_biop, other_biop = getConKnowSupportOps()
    if not isinstance(sql_tree, (*trivial_op, *eq_biop, *gl_biop, *other_biop)):
        debugger.warning(f"[conKnowSkeleton] Unsupported condition type: {type(sql_tree)}")
        return
    if isinstance(sql_tree, trivial_op):
        return

    left = sql_tree.this
    if isinstance(left, ColOrLitIns):
        columnValMask(left, alias_map)
    else:
        handleCommonOps(left, alias_map)

    if isinstance(sql_tree, SGE.Between):
        low = sql_tree.args["low"]
        high = sql_tree.args["high"]
        if isinstance(low, ColOrLitIns):
            columnValMask(low, alias_map)
        else:
            handleCommonOps(low, alias_map)
        if isinstance(high, ColOrLitIns):
            columnValMask(high, alias_map)
        else:
            handleCommonOps(high, alias_map)
        return
    if isinstance(sql_tree, SGE.In):
        expressions = sql_tree.expressions
        for expr in expressions:
            if isinstance(expr, ColOrLitIns):
                columnValMask(expr, alias_map)
            else:
                handleCommonOps(expr, alias_map)
        return

    right = sql_tree.expression
    if isinstance(right, ColOrLitIns):
        columnValMask(right, alias_map)
    else:
        handleCommonOps(right, alias_map)
    
    if isinstance(sql_tree, eq_biop):
        # EQ/NEQ -> EQ
        sql_tree_old = sql_tree.copy()
        sql_tree = SGE.EQ()
        sql_tree.set("this", sql_tree_old.this)
        sql_tree.set("expression", sql_tree_old.expression)
    elif isinstance(sql_tree, gl_biop):
        # LT/LTE/GT/GTE -> LT
        sql_tree_old = sql_tree.copy()
        sql_tree = SGE.LT()
        sql_tree.set("this", sql_tree_old.this)
        sql_tree.set("expression", sql_tree_old.expression)


@typechecked
def conKnowSkeleton(sql_str: str, alias_map: Dict[str, str]) -> str:
    sql_tree = utils.sqlStr2Tree(sql_str)
    _conKnowSkeleton(sql_tree, alias_map)
    return utils.getSQLStr(sql_tree)

# @typechecked
# def dimKnowSkeleton(sql_str: str, alias_map: Dict[str, str]) -> str:
#     valid_sql_str = "FROM a " + sql_str 
#     sql_tree = utils.sqlStr2Tree(valid_sql_str)

    