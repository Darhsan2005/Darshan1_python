password=input("enter the password:")
alpha=""
digit=""
special=""
for ch in password:
    if ch.alpha():
        alpha+=ch
    elif ch.digit():
        digit+=ch
    else:
        special+=ch
if len(digit)==2 and len(special)==1 and len(alpha)>=3:
    print("password valid")
else:
    print("password is invalid")