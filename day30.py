# class Customer:
#     def __init__(self,name,ph,email):
#         self.name=name
#         self.ph=ph
#         self.email=email
# class PlatiniumCustomer(Customer):
#     def __init__(self,name,ph,email,plat_id):
#         super().__init__(name,ph,email)
#         self.plat_id=plat_id
#     def display(self):
#         print(self.__dict__)
# p=PlatiniumCustomer('darshan',7619512334,'darshand2334@gmail.com',10)
# p.display()

# class imagecontent:
#     def apply_filter(self):
#         print("the filter is apply")
# class textcontent:
#     def check_grammer(self):
#         print("check the grammer")
# class scoialmediapost(imagecontent,textcontent):
#     def upload(self):
#         print("upload the photo")
# my_post=scoialmediapost()
# my_post.check_grammer()
# my_post.apply_filter()
# my_post.upload()

class messenger:
    def send_message(self):
        print("sending the message")
    def recieve_message(self):
        print("receiving the message")
class internal_message:
    pass
class whatsappmessenge:
    def send_message(self):
        print("sent the message")
    def recieve_message(self):
        print("text filter apply")
    def __init__(self):
        print("dp is sent")
    def set_stack(self):
        print("the stack is")
m = messenger()
im = internal_message()
wm = whatsappmessenge()
m.send_message()
m.recieve_message()
wm.send_message()
wm.recieve_message()
wm.set_stack()
