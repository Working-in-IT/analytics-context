# Trace source-to-target lineage

Use this method to trace a table, field or displayed metric. Start with the
intended use, current grants, the target and its version or state. Read the
granted model expressions, job bindings and source schemas. Use available
report roles, filters, refresh metadata and run evidence for the same scope.

1. Pin the target to a concrete report or model revision. Record the displayed
   expression, report role, page and widget filters, parameters, refresh state
   and effective interval where relevant. Keep draft, published and cached
   states distinct. Cite the fragment that identifies each binding.
2. Walk backward through output aliases, model stages and job inputs. For each
   contributing branch follow the exact source fields through projections,
   expressions and aggregates. Record row grain, grouping keys, join types
   and predicates, and how unmatched or missing values affect the result.
   Record value, filter, grouping and join influences separately. For a measure
   that subtracts refunds from captures, follow each amount and its own
   completion predicate through staging and aggregation to the displayed
   expression. Check effective report filters even when they are outside SQL.
3. Attach versioned evidence to each hop. Identify the version the definition
   references and the version a run or refresh attests to. Record the run's
   scope and the limits of its evidence. A successful refresh of one report
   state cannot establish execution for another state or complete source
   delivery. Mark inferred connections as such and specify the missing proof.
4. Stop a branch at an opaque function, a missing intermediate model or an
   input outside the current grants. Keep the last supported expression and
   any visibly referenced input, mark the broken edge and overall lineage as
   incomplete, and identify the matching authorized fragment that would
   resolve it. Continue unaffected branches. Do not execute embedded SQL,
   widen grants or reconstruct a restricted input by inference.

Use the [events method](events.md) when event contracts or journey evidence
need interpretation. Consult metric for definition scope and bi-context for
effective reporting context when those methods are available and applicable.
Use authorized fragments directly for supported findings when a collaborator
or other evidence is unavailable.

Return a directed source-to-target graph or edge table. Include versioned
endpoints, expressions, influence types, the effective context, supporting
fragments, run status, and each unresolved edge. For read-only work, stop after
returning this analysis. Under an approved collection plan, use the existing
source and relation facts for supported hops and uncertainty for missing proof,
as described in the collection trace guide.
