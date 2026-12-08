import plotly.express as px
import plotly.graph_objects as go

def histogram(q,color):
    f=go.Figure(go.Histogram(x=q.Median_gap,xbins=dict(start=-100,end=100.000001,size=10),marker_color=color,hovertemplate='Gap bin: %{x}%<br>Competitor rows: %{y}<extra></extra>'))
    f.update_xaxes(title='Median Price Gap (%)',range=[-100,100],ticksuffix='%')
    f.update_yaxes(title='Competitor records',rangemode='tozero')
    f.add_vline(x=0,line_dash='dot');return f

def scatter(q,top,colors):
    q=q.copy();q['Priority']=q.Key.isin(set(top)).map({True:'Top 15',False:'Other competitors'})
    f=px.scatter(q,x='Beat_us',y='Median_gap',color='Company',symbol='Priority',symbol_map={'Top 15':'diamond','Other competitors':'circle'},color_discrete_map=colors,hover_name='winner',hover_data={'Award_total':':,.2f','Median_gap':':.2f','Beat_us':True},labels={'Beat_us':'Competitor Wins Against Us','Median_gap':'Median Price Gap (%)','Award_total':'Reported award sum'})
    xmax=max(3,float(q.Beat_us.max())+.5) if len(q) else 3
    for x0,x1,y0,y1,color in [(0.5,1.5,0,100,'#e5ad45'),(1.5,xmax,0,100,'#d66a6a'),(.5,1.5,-100,0,'#58a98b'),(1.5,xmax,-100,0,'#6b9bcd')]:
        f.add_shape(type='rect',x0=x0,x1=x1,y0=y0,y1=y1,fillcolor=color,opacity=.12,line_width=0,layer='below')
    f.add_hline(y=0,line_dash='dot');f.add_vline(x=1.5,line_dash='dot')
    f.update_xaxes(range=[.5,xmax],dtick=1);f.update_yaxes(range=[-115,115],ticksuffix='%')
    for x,y,text,anchor in [(.52,108,'Occasional / higher price','left'),(xmax-.02,108,'Repeat / higher price','right'),(.52,-108,'Occasional / lower price','left'),(xmax-.02,-108,'Repeat / lower price','right')]:
        f.add_annotation(x=x,y=y,text=text,showarrow=False,xanchor=anchor,font=dict(size=10,color='#263e55'),bgcolor='rgba(255,255,255,0.85)')
    for t in f.data:
        if 'Top 15' in t.name: t.update(marker=dict(size=12,line=dict(width=1.5,color='#173c60'),opacity=1))
        else: t.update(marker=dict(size=6,opacity=.55))
    return f
