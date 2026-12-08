"""Conservative decision support; no invented comparable unit prices or win probabilities."""
def assess(cost, other, margin, benchmark, checks):
    landed=cost+other
    selling=landed/(1-margin/100) if cost>0 else None
    max_supplier=benchmark*(1-margin/100)-other if benchmark>0 else None
    tips=[]
    failed=[k for k,v in checks.items() if v=='Fails']
    unknown=[k for k,v in checks.items() if v=='Unknown']
    if failed: tips.append('Resolve failed mandatory requirements: '+', '.join(failed)+'.')
    if unknown: tips.append('Verify before bidding: '+', '.join(unknown)+'.')
    if cost<=0: tips.append('Obtain a current supplier quotation and confirm freight, packaging and other costs.')
    if benchmark<=0: tips.append('Verify a comparable historical unit price using quantity, specification, condition and delivery scope; award totals alone are insufficient.')
    if selling is not None and benchmark>0:
        if landed>benchmark: tips.append('Sourcing priority: landed cost already exceeds the benchmark; seek alternative authorized suppliers or negotiate cost.')
        elif selling>benchmark: tips.append('Pricing priority: review margin with management or negotiate supplier cost; matching historical price does not guarantee award.')
        else: tips.append('Price is within the verified benchmark at the requested margin; maintain compliance and confirm current market conditions.')
        if max_supplier is not None and cost>max_supplier: tips.append(f'Supplier cost reduction target: ${cost-max_supplier:,.2f} per unit at the chosen margin.')
    status='NO-GO' if failed else 'HOLD' if unknown or selling is None or benchmark<=0 or selling>benchmark else 'GO'
    return dict(status=status,landed=landed,selling=selling,max_supplier=max_supplier,profit=None if selling is None else selling-landed,tips=tips)
