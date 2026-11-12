# current_users=int(input("Enter the number of current users: "))
# new_users=50
# minutes=2
# total_users=current_users+(new_users*minutes)
# if total_users>1000:
#      print("launch a new server")
# else:
#     print("server is stable")
# uptime=97.5
# bill=50000
# if uptime>=99.9:
#      refund=0
# elif uptime>=98:
#      refund=bill*0.01
# else:
#     refund=bill*0.25
#     print("refund amount:",refund)
# weight = float(input("Enter the weight in kg: "))
# height = float(input("Enter the height in cm: "))
# height = height / 100
# bmi = weight / (height ** 2)
# if bmi < 18.5:
#     category = "Underweight"
# elif bmi < 25:
#     category = "Normal weight"
# elif bmi < 30:
#     category = "Overweight"
# else:
#     category = "Obese"
# print("BMI:", round(bmi, 2))
# print("Category:", category)
# age=int(input("enter the age:"))
# if age>=18:
#  print("adult")
# age=int(input("enter the age:"))
# if age>=18: 
#     print("eligible to vote") 
# else: 
#     print("not eligible to vote")
# number=int(input("enter the number:")) 
# if number>0: 
#  print("positive number") 
# elif number<0:
#  print("negative number") 
# else: 
#  print("zero")
num1=int(input("enter the first number:"))
num2=int(input("enter the second number:"))
num3=int(input("enter the third number:"))
if num1>num2 and num1>num3:
    print("the number num1 is larger:",num1)
elif num2>num3 and num2>num1:
    print("the number num2 is larger:",num2)
elif num3>num1 and num3>num2:
    print("the number is larger:",num3)
else:
    print("all numbers are equal")