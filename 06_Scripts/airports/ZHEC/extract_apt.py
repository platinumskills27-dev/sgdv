import ctypes as c,os
lib=c.CDLL('libarchive.so.13')
P=c.c_void_p
lib.archive_read_new.restype=P
a=P(lib.archive_read_new());lib.archive_read_support_format_all(a)
lib.archive_read_open_filename(a,os.path.expanduser('~/Downloads/ZHEC_Ezhou_XP12.rar').encode(),10240)
lib.archive_entry_pathname.restype=c.c_char_p
lib.archive_error_string.restype=c.c_char_p
e=P();buf=c.create_string_buffer(1<<24)
while lib.archive_read_next_header(a,c.byref(e))==0:
 n=(lib.archive_entry_pathname(e) or b'').decode(errors='replace')
 if n.endswith(('apt.dat','sam.xml')):
  l=lib.archive_read_data(a,buf,len(buf));print(n,l,lib.archive_error_string(a))
  if l>0:open(n.split('/')[-1],'wb').write(buf.raw[:l])
