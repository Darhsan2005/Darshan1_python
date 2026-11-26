# password=input("enter the password:")
# alpha=""
# digit=""
# special=""
# for ch in password:
#      if ch.isalpha():
#          alpha+=ch
#      elif ch.isdigit():
#          digit+=ch
#      else:
#          special+=ch
# if len(digit)==2 and len(special)==1 and len(alpha)>=3:
#     print("password valid")
# else:
#     print("password is invalid")
# print("hello wolrd".swapcase())
# print("HELLO WOLRD".swapcase())
# print("Hello World".swapcase())
password=input("enter a string:") 
alpha="" 
digit="" 
special="" 
for ch in password: 
     if ch.isalpha():
          alpha+=ch
     elif ch.isdigit():
          digit+=ch
     else:
          special+=ch
if len(alpha)>=5 and len(digit)==3 and len(special)==2:
     print("password valid")
else:
     print("passsword invalid")