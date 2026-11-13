# unnits=int(input("enter the number of units consumed:"))
# if unnits<=100:
#     bill=unnits*1
# elif unnits<=200:
#     bill=100*1+(unnits-100)*2
# else:
#     bill=100*1+100*2+(unnits-200)*5
#     print("electricity bill:",bill)
# a=int(input("enter the first number:"))
# b=int(input("enter the second number:"))
# c=int(input("enter the third number:"))
# if a==b and b==c and c==a:
#     print("equilateral triangle")
# elif a==b or b==c or c==a:
#     print("isosceles triangle")
# else:
#     print("scalene triangle")
# age=17
# has_id=False
# if age>=18:
#  if has_id:
#   print("entery allowed")
#  else:
#   print("show your id card")
# else:
#  print("too young for entry")
# age=1
# has_license=False
# if age>=18:
#     if has_license:
#         print("you can drive")
#     else:
#         print("you need a license to drive")
# else:

#     print("you are too young to drive")
# marks = 35
# attendance = 90 
# if marks>=35:
#   if attendance>=75:
#    print("Eligible for exam") 
#   else:
#    print("Attendance is low")
# else:
#    print("Failed in exam")
balance = 5000
withdraw = 3000
pin = 1234
entered_pin = 1234
if entered_pin==pin:
    if balance>=withdraw:
        print("withdrawal successful")
    else:
        print("insufficient balance")
else:
    print("incorrect pin")
