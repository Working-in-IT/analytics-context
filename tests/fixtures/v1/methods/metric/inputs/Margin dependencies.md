# Proposed scope change · include margin dependency definitions

Unit margin @8 divides Net revenue @3 minus Fulfillment cost @4 by Net revenue @3.
Net revenue @3 is the sum of settled sales less refunds for non-test shop payments in the
current UTC reporting window. These lines define direct metric references, not executions.

Fulfillment cost @4 resolves to Adjusted cost @2 for the same scope.
Adjusted cost @2 is defined in terms of Fulfillment cost @4. No base rule is supplied for
this pair in the proposed export, and no alternative revision is authorized.
