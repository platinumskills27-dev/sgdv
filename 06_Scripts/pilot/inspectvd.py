exec(open('06_Scripts/pilot/base.py').read())
for n in ['GE05','GE01','GE08','GE06','GE04','JWH16','Jetway_T3_LOD0 #0002','T3E',a.name]:
 o=s.objects[n]
 for m in o.data.materials[:2]:
  print(n,m.name,[(k.type,k.image.name if k.type=='TEX_IMAGE' and k.image else '') for k in m.node_tree.nodes],[(k.from_socket.name,k.to_socket.name) for k in m.node_tree.links if k.to_socket.name=='Alpha'])
print([i.name for i in s.objects if i.hide_render][:15])
